import json
import queue
import threading
import time
from datetime import datetime
import requests

from extensions import db, mqtt
from models import Sensor, SensorReading, Actuator, AutomationRule, log_event
from hardware_config import (
    MAX_HARDWARE_SENSORS,
    HARDWARE_BUSES,
    is_supported_hardware_sensor,
)

PRIORITY_RANK = {"CRITICAL": 0, "NORMAL": 1, "LOW": 2}
COMPARATOR_SPECIFICITY = {
    "==": 0, "eq": 0,
    ">=": 1, "gte": 1,
    "<=": 1, "lte": 1,
    ">":  2, "gt":  2,
    "<":  2, "lt":  2,
}

_api_poller_started = False
_api_poller_lock = threading.Lock()

# --- Node / Broker Connection Status (LWT) ---
_status_lock = threading.Lock()
_system_status = {
    "mqtt_connected": False,
    "esp32_online": None,
    "last_seen": None,
}

# --- SSE Live Telemetry Fan-Out ---
_sse_lock = threading.Lock()
_sse_subscribers = set()

# --- Rule Hysteresis Latch State ---
# rule_id -> {"sig": (source_sensor_id, comp, threshold_value, hyst), "latched": bool}
_rule_state_lock = threading.Lock()
_rule_states = {}


def get_system_status():
    with _status_lock:
        return {
            "mqtt_connected": _system_status["mqtt_connected"],
            "esp32_online": bool(_system_status["esp32_online"]),
            "last_seen": _system_status["last_seen"],
        }


def _update_esp32_status(is_online, log_transition=True):
    with _status_lock:
        previous = _system_status["esp32_online"]
        _system_status["esp32_online"] = is_online
        if is_online:
            _system_status["last_seen"] = datetime.utcnow().isoformat() + "Z"

    if log_transition and previous is not None and previous != is_online:
        if hasattr(mqtt, "app") and mqtt.app is not None:
            with mqtt.app.app_context():
                try:
                    log_event(
                        category="SYSTEM" if is_online else "ERROR",
                        source="ESP32-C3",
                        message=(
                            "Hardware node connected to MQTT broker."
                            if is_online
                            else "Hardware node went offline (MQTT LWT triggered)."
                        ),
                        severity="SUCCESS" if is_online else "ALERT",
                    )
                finally:
                    db.session.remove()


def subscribe_telemetry_stream():
    q = queue.Queue(maxsize=100)
    with _sse_lock:
        _sse_subscribers.add(q)
    return q


def unsubscribe_telemetry_stream(q):
    with _sse_lock:
        _sse_subscribers.discard(q)


def _broadcast_telemetry_event(readings_map, timestamp_str):
    if not readings_map:
        return
    event = {"timestamp": timestamp_str, "readings": readings_map}
    with _sse_lock:
        subscribers = list(_sse_subscribers)
    for q in subscribers:
        try:
            q.put_nowait(event)
        except queue.Full:
            try:
                q.get_nowait()
                q.put_nowait(event)
            except queue.Empty:
                pass


@mqtt.on_connect()
def handle_connect(client, userdata, flags, rc):
    if rc == 0:
        print("✅ Successfully connected to Mosquitto MQTT Broker!")
        with _status_lock:
            _system_status["mqtt_connected"] = True
        mqtt.subscribe("voltpulse/status")
        mqtt.subscribe("voltpulse/telemetry")
        publish_hardware_config()
    else:
        with _status_lock:
            _system_status["mqtt_connected"] = False
        print(f"❌ Failed to connect to MQTT broker. Return code: {rc}")


@mqtt.on_disconnect()
def handle_disconnect(*args):
    print("⚠️ Disconnected from Mosquitto MQTT Broker.")
    with _status_lock:
        _system_status["mqtt_connected"] = False
        _system_status["esp32_online"] = False


@mqtt.on_topic("voltpulse/status")
def handle_node_status(client, userdata, message):
    state = message.payload.decode("utf-8", errors="ignore").strip().lower()
    print(f"📡 ESP32 Node Status [{message.topic}]: {state}")
    if state == "online":
        _update_esp32_status(True)
    elif state == "offline":
        _update_esp32_status(False)


def publish_hardware_config():
    """Queries DB for active physical sensors and actuators, then publishes config + commands."""
    if not hasattr(mqtt, "app") or mqtt.app is None:
        return

    with mqtt.app.app_context():
        hardware_sensors = (
            Sensor.query.filter(
                Sensor.bus_interface.in_(HARDWARE_BUSES),
                Sensor.is_active.is_(True),
            )
            .order_by(Sensor.id)
            .all()
        )
        actuators = Actuator.query.order_by(Actuator.id).all()

        config_payload = {"sensors": [], "actuators": []}

        for s in hardware_sensors:
            if not is_supported_hardware_sensor(s.bus_interface, s.address_pin):
                print(
                    f"⚠️ Skipping unsupported hardware sensor configuration: {s.identifier}"
                )
                continue
            if len(config_payload["sensors"]) >= MAX_HARDWARE_SENSORS:
                print(f"⚠️ ESP32 sensor limit reached; skipping {s.identifier}.")
                continue
            config_payload["sensors"].append(
                {"id": s.identifier, "bus": s.bus_interface, "pin": s.address_pin}
            )

        for a in actuators:
            duty = int(a.pwm_duty if a.pwm_duty is not None else 100)
            config_payload["actuators"].append(
                {
                    "id": a.identifier,
                    "type": a.channel_type,
                    "state": 1 if a.current_state else 0,
                    "duty": (
                        duty
                        if a.channel_type == "MOSFET"
                        else (100 if a.current_state else 0)
                    ),
                }
            )

        payload_str = json.dumps(config_payload)
        print(f"📡 Broadcasting to MQTT: {payload_str}")
        mqtt.publish("voltpulse/config", payload_str, retain=True)
        for actuator in actuators:
            duty = int(actuator.pwm_duty if actuator.pwm_duty is not None else 100)
            command = {
                "id": actuator.identifier,
                "state": 1 if actuator.current_state else 0,
                "duty": (
                    duty
                    if actuator.channel_type == "MOSFET"
                    else (100 if actuator.current_state else 0)
                ),
            }
            mqtt.publish("voltpulse/actuators/cmd", json.dumps(command))


def _evaluate_condition_with_hysteresis(current_val, comp, threshold, hysteresis, was_latched):
    """
    Evaluates a rule condition.
    - '>', '>=', '<', '<=' use hysteresis as a latching deadband after triggering.
    - '==' uses hysteresis as an immediate tolerance band: [threshold - hyst, threshold + hyst].
    """
    hyst = max(0.0, float(hysteresis or 0.0))
    if comp in (">", "gt"):
        return current_val > (threshold - hyst) if was_latched else current_val > threshold
    if comp in (">=", "gte"):
        return current_val >= (threshold - hyst) if was_latched else current_val >= threshold
    if comp in ("<", "lt"):
        return current_val < (threshold + hyst) if was_latched else current_val < threshold
    if comp in ("<=", "lte"):
        return current_val <= (threshold + hyst) if was_latched else current_val <= threshold
    if comp in ("==", "eq"):
        if hyst > 0:
            return abs(current_val - threshold) <= hyst
        return current_val == threshold
    return False


def evaluate_automation_rules(readings_map, only_actuator_id=None):
    """
    Evaluates active automation rules against {sensor_identifier: float_value}.
    Supports:
      - Deadband hysteresis per rule
      - Skipping actuators locked in MANUAL mode (while keeping latch state up to date)
      - Priority > closest threshold > latched hysteresis > specificity > rule ID tie-breaking
    Must be called inside a Flask app context.
    """
    if not readings_map:
        return

    all_active_rules = AutomationRule.query.filter_by(is_active=True).all()
    if only_actuator_id is None:
        active_ids = {r.id for r in all_active_rules}
        with _rule_state_lock:
            for stale_id in list(_rule_states.keys()):
                if stale_id not in active_ids:
                    del _rule_states[stale_id]
        rules_to_eval = all_active_rules
    else:
        rules_to_eval = [
            r for r in all_active_rules if r.target_actuator_id == only_actuator_id
        ]

    matched_by_actuator = {}

    for rule in rules_to_eval:
        if not rule.sensor or not rule.actuator:
            continue

        sensor_id_str = rule.sensor.identifier
        current_val = readings_map.get(sensor_id_str)
        if current_val is None or current_val == "--":
            continue

        try:
            current_val = float(current_val)
        except (TypeError, ValueError):
            continue

        comp = str(rule.comparator).strip().lower()
        hyst = max(0.0, float(rule.hysteresis or 0.0))
        sig = (rule.source_sensor_id, comp, float(rule.threshold_value), hyst)

        with _rule_state_lock:
            prev = _rule_states.get(rule.id)
            was_latched = bool(prev and prev.get("sig") == sig and prev.get("latched"))

        condition_met = _evaluate_condition_with_hysteresis(
            current_val, comp, float(rule.threshold_value), hyst, was_latched
        )

        with _rule_state_lock:
            _rule_states[rule.id] = {"sig": sig, "latched": condition_met}

        hyst_note = f" (±{hyst:g}, latched={was_latched})" if hyst > 0 else ""
        print(
            f"🔍 Rule '{rule.rule_name}': {sensor_id_str} is {current_val} {comp} "
            f"{rule.threshold_value}{hyst_note} -> Met: {condition_met}"
        )

        if condition_met:
            matched_by_actuator.setdefault(rule.actuator.id, []).append(
                (rule, current_val, comp, was_latched)
            )

    state_changed = False

    for actuator_id, matches in matched_by_actuator.items():
        best_rank = min(
            PRIORITY_RANK.get(str(r.priority).upper(), 1) for r, _, _, _ in matches
        )
        top_matches = [
            m
            for m in matches
            if PRIORITY_RANK.get(str(m[0].priority).upper(), 1) == best_rank
        ]

        sensor_ids = {r.source_sensor_id for r, _, _, _ in top_matches}
        if len(sensor_ids) == 1:
            winning_rule, winning_val, _, _ = min(
                top_matches,
                key=lambda m: (
                    abs(m[1] - m[0].threshold_value),
                    0 if (m[3] and float(m[0].hysteresis or 0.0) > 0) else 1,
                    COMPARATOR_SPECIFICITY.get(m[2], 3),
                    m[0].id,
                ),
            )
        else:
            winning_rule, winning_val, _, _ = min(top_matches, key=lambda m: m[0].id)

        actuator = winning_rule.actuator
        control_mode = str(actuator.control_mode or "AUTO").upper()
        if control_mode == "MANUAL":
            print(
                f"🔒 Skipped '{winning_rule.rule_name}': {actuator.identifier} is locked in MANUAL mode."
            )
            continue

        target_state_bool = str(winning_rule.target_command).upper() in (
            "ON",
            "1",
            "ENGAGE",
            "TRUE",
        )

        desired_duty = actuator.pwm_duty if actuator.pwm_duty is not None else 100
        if (
            actuator.channel_type == "MOSFET"
            and target_state_bool
            and winning_rule.target_pwm is not None
        ):
            desired_duty = max(0, min(100, int(winning_rule.target_pwm)))
            if desired_duty == 0:
                target_state_bool = False

        needs_update = (actuator.current_state != target_state_bool) or (
            actuator.channel_type == "MOSFET"
            and target_state_bool
            and actuator.pwm_duty != desired_duty
        )

        if needs_update:
            print(
                f"⚡ Executing Winner '{winning_rule.rule_name}' on {actuator.identifier}!"
            )
            actuator.current_state = target_state_bool
            if actuator.channel_type == "MOSFET" and target_state_bool:
                actuator.pwm_duty = desired_duty
            db.session.commit()

            state_str = (
                f"ENGAGED ({actuator.pwm_duty}%)"
                if (target_state_bool and actuator.channel_type == "MOSFET")
                else ("ENGAGED" if target_state_bool else "DISENGAGED")
            )
            log_event(
                category="AUTOMATION",
                source=winning_rule.rule_name,
                message=(
                    f"Triggered {actuator.identifier} ({state_str}). "
                    f"Condition met: {winning_val} {winning_rule.comparator} {winning_rule.threshold_value}."
                ),
                severity="SUCCESS",
            )
            state_changed = True
        else:
            print(
                f"⏸️ Skipped: {actuator.identifier} is already at target state ({winning_rule.rule_name})."
            )

    if state_changed:
        publish_hardware_config()


def fetch_api_sensor_value(url, timeout=3):
    """Fetches a numeric reading from an external HTTP/HTTPS API endpoint."""
    response = requests.get(url, timeout=timeout)
    response.raise_for_status()
    try:
        value = response.json()
    except ValueError:
        value = response.text.strip('" ')
    return float(value)


def poll_api_sensors_once(app):
    """Polls all active API sensors, applies calibration, logs readings, broadcasts to SSE, and evaluates rules."""
    with app.app_context():
        try:
            api_sensors = Sensor.query.filter_by(
                bus_interface="API", is_active=True
            ).all()
            if not api_sensors:
                return

            timeout = app.config.get("EXTERNAL_API_TIMEOUT", 3)
            readings_map = {}

            for sensor in api_sensors:
                try:
                    raw_val = fetch_api_sensor_value(
                        sensor.address_pin, timeout=timeout
                    )
                    calibrated_val = sensor.apply_calibration(raw_val)
                    db.session.add(
                        SensorReading(sensor_id=sensor.id, value=calibrated_val)
                    )
                    readings_map[sensor.identifier] = calibrated_val
                except Exception as exc:
                    app.logger.warning(
                        "API sensor poll failed for %s: %s", sensor.identifier, exc
                    )

            if readings_map:
                db.session.commit()
                ts_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
                _broadcast_telemetry_event(readings_map, ts_str)
                evaluate_automation_rules(readings_map)
        except Exception as exc:
            db.session.rollback()
            app.logger.error("API poller error: %s", exc)
        finally:
            db.session.remove()


def start_api_sensor_poller(app, interval_seconds=5):
    """Starts a single daemon thread to poll API sensors and run their automation rules."""
    global _api_poller_started
    with _api_poller_lock:
        if _api_poller_started:
            return
        _api_poller_started = True

    def _loop():
        while True:
            poll_api_sensors_once(app)
            time.sleep(interval_seconds)

    thread = threading.Thread(target=_loop, name="api-sensor-poller", daemon=True)
    thread.start()


@mqtt.on_topic("voltpulse/telemetry")
def handle_telemetry(client, userdata, message):
    """Intercepts live MQTT telemetry, applies calibration, saves readings, broadcasts to SSE, and evaluates rules."""
    payload = message.payload.decode("utf-8")
    print(f"\n📥 MQTT RECV [{message.topic}]: {payload}")

    if not hasattr(mqtt, "app") or mqtt.app is None:
        print("❌ ERROR: App context missing from MQTT.")
        return

    with mqtt.app.app_context():
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            print("❌ ERROR: Incoming telemetry is not valid JSON.")
            return

        _update_esp32_status(True)

        try:
            readings_map = {}
            for identifier, value in data.items():
                if value is None or value == "--":
                    continue

                sensor = Sensor.query.filter_by(
                    identifier=identifier, is_active=True
                ).first()
                if sensor:
                    try:
                        calibrated_val = sensor.apply_calibration(value)
                        db.session.add(
                            SensorReading(sensor_id=sensor.id, value=calibrated_val)
                        )
                        readings_map[identifier] = calibrated_val
                    except Exception as e:
                        print(f"❌ DB Error for {identifier}: {e}")

            db.session.commit()

            if readings_map:
                print(
                    f"💾 Committed {len(readings_map)} calibrated sensor readings to the database."
                )
                ts_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
                _broadcast_telemetry_event(readings_map, ts_str)
                evaluate_automation_rules(readings_map)
        except Exception as exc:
            db.session.rollback()
            print(f"❌ Telemetry processing failed: {exc}")
        finally:
            db.session.remove()