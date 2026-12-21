import math
import json
import queue
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from flask import Blueprint, Response, jsonify, current_app, request, stream_with_context
from flask_login import login_required
import requests

from mqtt_handler import (
    publish_hardware_config,
    fetch_api_sensor_value,
    evaluate_automation_rules,
    get_system_status,
    subscribe_telemetry_stream,
    unsubscribe_telemetry_stream,
)
from models import db, Sensor, SensorReading, Actuator, AutomationRule, ActivityLog, log_event
from hardware_config import (
    MAX_HARDWARE_SENSORS,
    HARDWARE_BUSES,
    GPIO_BUSES,
    is_supported_hardware_sensor,
)

api_bp = Blueprint("api", __name__)

def _validated_sensor_data(data):
    if not isinstance(data, dict):
        return None, "A JSON object is required."

    identifier = str(data.get("identifier") or "").strip()
    name = str(data.get("name") or "").strip()
    bus = str(data.get("bus_interface") or "").strip().upper()
    address_pin = str(data.get("address_pin") or "").strip()
    measurement_unit = str(data.get("measurement_unit") or "").strip()

    raw_scale = data.get("calibration_scale", 1.0)
    raw_offset = data.get("calibration_offset", 0.0)

    try:
        calibration_scale = 1.0 if raw_scale in (None, "") else float(raw_scale)
        calibration_offset = 0.0 if raw_offset in (None, "") else float(raw_offset)
    except (TypeError, ValueError):
        return None, "Calibration scale and offset must be valid numbers."

    if not math.isfinite(calibration_scale) or not math.isfinite(calibration_offset):
        return None, "Calibration scale and offset must be finite numbers."
    if calibration_scale == 0:
        return None, "Calibration scale cannot be 0."

    if not identifier or len(identifier) > 20:
        return None, "Identifier is required and must be 20 characters or fewer."
    if not name or len(name) > 100:
        return None, "Name is required and must be 100 characters or fewer."
    if not measurement_unit or len(measurement_unit) > 10:
        return None, "Unit is required and must be 10 characters or fewer."
    if not address_pin:
        return None, "Address, pin, or URL is required."
    if bus not in ("ADC", "DIGITAL", "I2C", "API"):
        return None, "Bus interface must be ADC, DIGITAL, I2C, or API."

    if bus == "API":
        try:
            parsed_url = urlsplit(address_pin)
            if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
                return None, "API sensor address must be an HTTP or HTTPS URL."
        except ValueError:
            return None, "API sensor address must be a valid HTTP or HTTPS URL."
    elif not is_supported_hardware_sensor(bus, address_pin):
        if bus in GPIO_BUSES:
            return None, f"ESP32-C3 {bus} pins must be GPIO 0 through 4."
        return None, "I2C channel must be 0x40_T, 0x40_H, or 0x23."

    return {
        "identifier": identifier,
        "name": name,
        "bus_interface": bus,
        "address_pin": address_pin,
        "measurement_unit": measurement_unit,
        "calibration_scale": calibration_scale,
        "calibration_offset": calibration_offset,
    }, None


def _active_hardware_sensor_count(exclude_sensor_id=None):
    query = Sensor.query.filter(
        Sensor.is_active.is_(True),
        Sensor.bus_interface.in_(HARDWARE_BUSES),
    )
    if exclude_sensor_id is not None:
        query = query.filter(Sensor.id != exclude_sensor_id)
    return sum(
        is_supported_hardware_sensor(sensor.bus_interface, sensor.address_pin)
        for sensor in query.all()
    )


def _find_hardware_pin_conflict(bus, pin, exclude_sensor_id=None):
    if bus == "API":
        return None

    query = Sensor.query
    if exclude_sensor_id is not None:
        query = query.filter(Sensor.id != exclude_sensor_id)

    if bus in GPIO_BUSES:
        return query.filter(
            Sensor.bus_interface.in_(GPIO_BUSES),
            Sensor.address_pin == pin,
        ).first()

    return query.filter_by(bus_interface=bus, address_pin=pin).first()


@api_bp.route("/telemetry/recent")
@login_required
def get_recent_telemetry():
    """Returns the latest value and recent sparkline history for all active sensors in one call."""
    try:
        limit = int(request.args.get("limit", 24))
        limit = max(1, min(limit, 100))
    except ValueError:
        limit = 24

    sensors = Sensor.query.filter_by(is_active=True).order_by(Sensor.id).all()
    payload = {}

    for sensor in sensors:
        readings = (
            SensorReading.query.filter_by(sensor_id=sensor.id)
            .order_by(SensorReading.timestamp.desc())
            .limit(limit)
            .all()
        )
        readings.reverse()
        values = [r.value for r in readings]
        payload[sensor.identifier] = {
            "latest": values[-1] if values else "--",
            "values": values,
        }

    return jsonify({"status": "success", "sensors": payload}), 200


@api_bp.route("/status")
@login_required
def system_status():
    return jsonify(get_system_status()), 200


@api_bp.route("/telemetry/<identifier>")
@login_required
def get_sensor_telemetry(identifier):
    sensor = Sensor.query.filter_by(identifier=identifier, is_active=True).first_or_404()

    latest = (
        SensorReading.query.filter_by(sensor_id=sensor.id)
        .order_by(SensorReading.timestamp.desc())
        .first()
    )

    if sensor.bus_interface == "API":
        if latest and (datetime.utcnow() - latest.timestamp) < timedelta(seconds=10):
            return jsonify({"value": latest.value})

        try:
            raw_val = fetch_api_sensor_value(
                sensor.address_pin,
                timeout=current_app.config["EXTERNAL_API_TIMEOUT"],
            )
            val = sensor.apply_calibration(raw_val)
            db.session.add(SensorReading(sensor_id=sensor.id, value=val))
            db.session.commit()
            evaluate_automation_rules({sensor.identifier: val})
            return jsonify({"value": val})
        except (requests.RequestException, TypeError, ValueError) as error:
            current_app.logger.warning(
                "API sensor request failed for %s: %s", identifier, error
            )
            return jsonify({"value": "--"})

    return jsonify({"value": latest.value if latest else "--"})


# --- SENSORS ---
# --- SENSORS ---
@api_bp.route("/sensors/add", methods=["POST"])
@login_required
def add_sensor():
    data, error = _validated_sensor_data(request.get_json(silent=True))
    if error:
        return jsonify({"status": "error", "message": error}), 400

    identifier = data["identifier"]
    bus = data["bus_interface"]
    pin = data["address_pin"]

    if Sensor.query.filter_by(identifier=identifier).first():
        return jsonify({"status": "error", "message": "A sensor with this Identifier already exists."}), 409

    conflict = _find_hardware_pin_conflict(bus, pin)
    if conflict:
        return jsonify({
            "status": "error",
            "message": f"Conflict: Pin/Address '{pin}' is already allocated to '{conflict.identifier}' ({conflict.bus_interface}).",
        }), 409

    if bus in HARDWARE_BUSES and _active_hardware_sensor_count() >= MAX_HARDWARE_SENSORS:
        return jsonify({
            "status": "error",
            "message": f"The ESP32 supports at most {MAX_HARDWARE_SENSORS} configured sensors.",
        }), 409

    new_sensor = Sensor(
        identifier=data["identifier"],
        name=data["name"],
        bus_interface=bus,
        address_pin=pin,
        measurement_unit=data["measurement_unit"],
        calibration_scale=data["calibration_scale"],
        calibration_offset=data["calibration_offset"],
        is_active=True,
    )

    db.session.add(new_sensor)
    db.session.commit()

    log_event(
        "CONFIG",
        new_sensor.identifier,
        f"New transducer provisioned: {new_sensor.name} (scale={new_sensor.calibration_scale:g}, offset={new_sensor.calibration_offset:g})",
        "INFO",
    )
    publish_hardware_config()

    return jsonify({"status": "success", "message": "Transducer provisioned successfully."}), 200


@api_bp.route("/sensors/<int:sensor_id>/edit", methods=["POST"])
@login_required
def edit_sensor(sensor_id):
    sensor = Sensor.query.get_or_404(sensor_id)
    data, error = _validated_sensor_data(request.get_json(silent=True))
    if error:
        return jsonify({"status": "error", "message": error}), 400

    identifier = data["identifier"]
    bus = data["bus_interface"]
    pin = data["address_pin"]

    id_overlap = Sensor.query.filter(Sensor.id != sensor_id, Sensor.identifier == identifier).first()
    if id_overlap:
        return jsonify({"status": "error", "message": "Identifier is already in use by another sensor."}), 409

    pin_overlap = _find_hardware_pin_conflict(bus, pin, exclude_sensor_id=sensor_id)
    if pin_overlap:
        return jsonify({
            "status": "error",
            "message": f"Conflict: Pin/Address '{pin}' is already allocated to '{pin_overlap.identifier}' ({pin_overlap.bus_interface}).",
        }), 409

    if sensor.is_active and bus in HARDWARE_BUSES:
        if _active_hardware_sensor_count(exclude_sensor_id=sensor_id) >= MAX_HARDWARE_SENSORS:
            return jsonify({
                "status": "error",
                "message": f"The ESP32 supports at most {MAX_HARDWARE_SENSORS} configured sensors.",
            }), 409

    sensor.identifier = data["identifier"]
    sensor.name = data["name"]
    sensor.bus_interface = bus
    sensor.address_pin = pin
    sensor.measurement_unit = data["measurement_unit"]
    sensor.calibration_scale = data["calibration_scale"]
    sensor.calibration_offset = data["calibration_offset"]

    db.session.commit()

    log_event(
        "CONFIG",
        sensor.identifier,
        f"Transducer settings updated (scale={sensor.calibration_scale:g}, offset={sensor.calibration_offset:g}).",
        "INFO",
    )
    publish_hardware_config()

    return jsonify({"status": "success", "message": "Transducer settings updated."}), 200


@api_bp.route('/sensors/<int:sensor_id>/delete', methods=['POST'])
@login_required
def delete_sensor(sensor_id):
    sensor = Sensor.query.get_or_404(sensor_id)
    identifier = sensor.identifier
    
    db.session.delete(sensor)
    db.session.commit()

    log_event("CONFIG", identifier, "Transducer permanently decommissioned.", "WARNING")
    publish_hardware_config()
    
    return jsonify({"status": "success", "message": "Transducer permanently decommissioned."}), 200


# --- ACTUATORS ---
@api_bp.route("/actuators")
@login_required
def actuators():
    actuators_list = Actuator.query.order_by(Actuator.id).all()
    actuators_data = [
        {
            "id": a.id,
            "identifier": a.identifier,
            "name": a.name,
            "channel_type": a.channel_type,
            "current_state": a.current_state,
            "pwm_duty": a.pwm_duty if a.pwm_duty is not None else 100,
        }
        for a in actuators_list
    ]
    return jsonify({"actuators": actuators_data})


@api_bp.route("/actuators/<int:act_id>/toggle", methods=["POST"])
@login_required
def toggle_actuator(act_id):
    act = Actuator.query.get_or_404(act_id)
    data = request.get_json(silent=True) or {}

    if act.channel_type == "MOSFET" and "pwm_duty" in data and data["pwm_duty"] is not None:
        try:
            duty = max(0, min(100, int(data["pwm_duty"])))
        except (TypeError, ValueError):
            return jsonify({"status": "error", "message": "PWM duty must be an integer between 0 and 100."}), 400
        act.pwm_duty = duty
        if "current_state" in data:
            act.current_state = bool(data["current_state"]) and duty > 0
        else:
            act.current_state = duty > 0
    else:
        act.current_state = bool(data.get("current_state", False))
        if act.channel_type == "MOSFET" and act.current_state and (act.pwm_duty or 0) == 0:
            act.pwm_duty = 100

    db.session.commit()

    if act.channel_type == "MOSFET" and act.current_state:
        state_str = f"ENGAGED ({act.pwm_duty}% PWM)"
    else:
        state_str = "ENGAGED" if act.current_state else "DISENGAGED"

    log_event(
        category="USER_ACTION",
        source=act.identifier,
        message=f"Manual override via Control Center. State set to {state_str}.",
        severity="INFO",
    )

    publish_hardware_config()

    return jsonify(
        {
            "status": "success",
            "message": f"Hardware channel {state_str}.",
            "actuator": {
                "id": act.id,
                "identifier": act.identifier,
                "name": act.name,
                "channel_type": act.channel_type,
                "current_state": act.current_state,
                "pwm_duty": act.pwm_duty if act.pwm_duty is not None else 100,
            },
        }
    ), 200

@api_bp.route('/actuators/<int:act_id>/edit', methods=['POST'])
@login_required
def edit_actuator(act_id):
    act = Actuator.query.get_or_404(act_id)
    data = request.json
    
    overlap = Actuator.query.filter(Actuator.id != act_id, Actuator.identifier == data.get('identifier')).first()
    if overlap:
        return jsonify({"status": "error", "message": "Identifier is already in use by another actuator."}), 409

    act.identifier = data.get('identifier')
    act.name = data.get('name')
    act.channel_type = data.get('channel_type')
    
    db.session.commit()
    
    log_event("CONFIG", act.identifier, f"Actuator logical name updated to '{act.name}'.", "INFO")
    return jsonify({"status": "success", "message": "Actuator firmware updated."}), 200


# --- AUTOMATION RULES ---
# --- AUTOMATION RULES ---
@api_bp.route("/rules/add", methods=["POST"])
@login_required
def add_rule():
    data = request.get_json(silent=True) or {}
    rule_name = str(data.get("rule_name") or "").strip()
    comparator = str(data.get("comparator") or "").strip().lower()
    target_command = str(data.get("target_command") or "").strip().lower()
    priority = str(data.get("priority") or "NORMAL").strip().upper()

    if not rule_name:
        return jsonify({"status": "error", "message": "Rule name is required."}), 400
    if comparator not in ("gt", "gte", "lt", "lte", "eq"):
        return jsonify({"status": "error", "message": "Invalid comparator."}), 400
    if target_command not in ("on", "off"):
        return jsonify({"status": "error", "message": "Target command must be 'on' or 'off'."}), 400

    try:
        source_sensor_id = int(data.get("source_sensor"))
        target_actuator_id = int(data.get("target_actuator"))
        threshold_value = float(data.get("threshold_value"))
    except (TypeError, ValueError):
        return jsonify({"status": "error", "message": "Invalid sensor, actuator, or threshold."}), 400

    source_sensor = Sensor.query.filter_by(id=source_sensor_id, is_active=True).first()
    if not source_sensor:
        return jsonify({"status": "error", "message": "Selected sensor does not exist or is inactive."}), 400

    target_actuator = Actuator.query.get(target_actuator_id)
    if not target_actuator:
        return jsonify({"status": "error", "message": "Selected actuator does not exist."}), 400

    # Parse optional PWM duty cycle for MOSFET "on" rules
    target_pwm = None
    raw_pwm = data.get("target_pwm")
    if target_actuator.channel_type == "MOSFET" and target_command == "on" and raw_pwm not in (None, ""):
        try:
            target_pwm = max(0, min(100, int(raw_pwm)))
        except (TypeError, ValueError):
            return jsonify({"status": "error", "message": "Target PWM must be an integer between 0 and 100."}), 400

    duplicate = AutomationRule.query.filter_by(
        source_sensor_id=source_sensor_id,
        comparator=comparator,
        threshold_value=threshold_value,
        target_actuator_id=target_actuator_id,
    ).first()
    if duplicate:
        return jsonify({"status": "error", "message": "Conflict: An identical rule condition already exists for this actuator."}), 409

    new_rule = AutomationRule(
        rule_name=rule_name,
        description=data.get("rule_desc"),
        priority=priority,
        source_sensor_id=source_sensor_id,
        comparator=comparator,
        threshold_value=threshold_value,
        target_actuator_id=target_actuator_id,
        target_command=target_command,
        target_pwm=target_pwm,
        is_active=True,
    )

    db.session.add(new_rule)
    db.session.commit()

    log_event("CONFIG", new_rule.rule_name, "New automation rule deployed.", "SUCCESS")
    return jsonify({"status": "success", "message": "Rule successfully deployed to automation loop!"}), 200


@api_bp.route("/rules/<int:rule_id>/edit", methods=["POST"])
@login_required
def edit_rule(rule_id):
    rule = AutomationRule.query.get_or_404(rule_id)
    data = request.get_json(silent=True) or {}
    rule_name = str(data.get("rule_name") or "").strip()
    comparator = str(data.get("comparator") or "").strip().lower()
    target_command = str(data.get("target_command") or "").strip().lower()
    priority = str(data.get("priority") or "NORMAL").strip().upper()

    if not rule_name:
        return jsonify({"status": "error", "message": "Rule name is required."}), 400
    if comparator not in ("gt", "gte", "lt", "lte", "eq"):
        return jsonify({"status": "error", "message": "Invalid comparator."}), 400
    if target_command not in ("on", "off"):
        return jsonify({"status": "error", "message": "Target command must be 'on' or 'off'."}), 400

    try:
        source_sensor_id = int(data.get("source_sensor"))
        target_actuator_id = int(data.get("target_actuator"))
        threshold_value = float(data.get("threshold_value"))
    except (TypeError, ValueError):
        return jsonify({"status": "error", "message": "Invalid sensor, actuator, or threshold."}), 400

    source_sensor = Sensor.query.filter_by(id=source_sensor_id, is_active=True).first()
    if not source_sensor:
        return jsonify({"status": "error", "message": "Selected sensor does not exist or is inactive."}), 400

    target_actuator = Actuator.query.get(target_actuator_id)
    if not target_actuator:
        return jsonify({"status": "error", "message": "Selected actuator does not exist."}), 400

    # Parse optional PWM duty cycle for MOSFET "on" rules (clears to None for relays or "off")
    target_pwm = None
    raw_pwm = data.get("target_pwm")
    if target_actuator.channel_type == "MOSFET" and target_command == "on" and raw_pwm not in (None, ""):
        try:
            target_pwm = max(0, min(100, int(raw_pwm)))
        except (TypeError, ValueError):
            return jsonify({"status": "error", "message": "Target PWM must be an integer between 0 and 100."}), 400

    duplicate = AutomationRule.query.filter(
        AutomationRule.id != rule_id,
        AutomationRule.source_sensor_id == source_sensor_id,
        AutomationRule.comparator == comparator,
        AutomationRule.threshold_value == threshold_value,
        AutomationRule.target_actuator_id == target_actuator_id,
    ).first()
    if duplicate:
        return jsonify({"status": "error", "message": "Conflict: An identical rule condition already exists for this actuator."}), 409

    rule.rule_name = rule_name
    rule.description = data.get("rule_desc")
    rule.priority = priority
    rule.source_sensor_id = source_sensor_id
    rule.comparator = comparator
    rule.threshold_value = threshold_value
    rule.target_actuator_id = target_actuator_id
    rule.target_command = target_command
    rule.target_pwm = target_pwm

    db.session.commit()

    log_event("CONFIG", rule.rule_name, "Rule logic updated.", "INFO")
    return jsonify({"status": "success", "message": f"Rule '{rule.rule_name}' updated successfully."}), 200


@api_bp.route('/rules/<int:rule_id>/toggle', methods=['POST'])
@login_required
def toggle_rule(rule_id):
    rule = AutomationRule.query.get_or_404(rule_id)
    data = request.json
    
    rule.is_active = data.get('is_active', False)
    db.session.commit()
    
    state_text = "armed and monitoring" if rule.is_active else "disabled"
    
    log_event("USER_ACTION", rule.rule_name, f"Automation logic {state_text}.", "WARNING" if not rule.is_active else "INFO")
    return jsonify({"status": "success", "message": f"Rule '{rule.rule_name}' is now {state_text}."}), 200

@api_bp.route('/rules/<int:rule_id>/delete', methods=['POST'])
@login_required
def delete_rule(rule_id):
    rule = AutomationRule.query.get_or_404(rule_id)
    rule_name = rule.rule_name
    
    db.session.delete(rule)
    db.session.commit()
    
    log_event("CONFIG", rule_name, "Automation rule permanently decommissioned.", "WARNING")
    return jsonify({"status": "success", "message": "Automation rule permanently decommissioned."}), 200

# --- ACTIVITY LOG MANAGEMENT ---
@api_bp.route('/logs/<int:log_id>/delete', methods=['POST'])
@login_required
def delete_log(log_id):
    log = ActivityLog.query.get_or_404(log_id)
    db.session.delete(log)
    db.session.commit()
    return jsonify({"status": "success", "message": "Log entry removed from archive."}), 200

@api_bp.route('/logs/clear', methods=['POST'])
@login_required
def clear_logs():
    try:
        # Fast SQLAlchemy method to delete all rows in a table
        db.session.query(ActivityLog).delete()
        db.session.commit()
        return jsonify({"status": "success", "message": "Audit buffer cleared successfully."}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"status": "error", "message": "Failed to clear audit buffer."}), 500



def _parse_utc_naive(iso_str):
    dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


@api_bp.route("/history/<identifier>")
@login_required
def get_sensor_history(identifier):
    """
    Time-Series API for Sensor History.
    Query parameters:
    - limit: int (1..2000, default 100)
    - start: ISO 8601 UTC timestamp
    - end: ISO 8601 UTC timestamp
    """
    sensor = Sensor.query.filter_by(identifier=identifier, is_active=True).first_or_404()
    query = SensorReading.query.filter_by(sensor_id=sensor.id)

    start_time_str = request.args.get("start")
    end_time_str = request.args.get("end")

    if start_time_str:
        try:
            start_time = _parse_utc_naive(start_time_str)
            query = query.filter(SensorReading.timestamp >= start_time)
        except ValueError:
            return jsonify({"status": "error", "message": "Invalid 'start' timestamp format. Use ISO 8601."}), 400

    if end_time_str:
        try:
            end_time = _parse_utc_naive(end_time_str)
            query = query.filter(SensorReading.timestamp <= end_time)
        except ValueError:
            return jsonify({"status": "error", "message": "Invalid 'end' timestamp format. Use ISO 8601."}), 400

    try:
        samples = int(request.args.get("limit", 100))
        samples = max(1, min(samples, 2000))
    except ValueError:
        samples = 100

    if start_time_str and end_time_str:
        readings = query.order_by(SensorReading.timestamp.asc()).limit(samples).all()
    else:
        readings = query.order_by(SensorReading.timestamp.desc()).limit(samples).all()
        readings.reverse()

    timestamps = [r.timestamp.strftime("%Y-%m-%d %H:%M:%S") for r in readings]
    values = [r.value for r in readings]

    rules = (
        AutomationRule.query.filter_by(source_sensor_id=sensor.id, is_active=True)
        .order_by(AutomationRule.id)
        .all()
    )
    rules_payload = [
        {
            "id": r.id,
            "rule_name": r.rule_name,
            "comparator": r.comparator,
            "threshold_value": r.threshold_value,
            "priority": r.priority,
            "actuator_name": r.actuator.name if r.actuator else "",
            "target_command": r.target_command,
            "target_pwm": r.target_pwm,
        }
        for r in rules
    ]

    return jsonify(
        {
            "status": "success",
            "identifier": sensor.identifier,
            "sensor_name": sensor.name,
            "unit": sensor.measurement_unit,
            "samples_returned": len(values),
            "timestamps": timestamps,
            "values": values,
            "rules": rules_payload,
        }
    ), 200


@api_bp.route("/stream/telemetry")
@login_required
def stream_telemetry():
    """Server-Sent Events (SSE) live stream of incoming sensor readings."""
    sensors_param = request.args.get("sensors", "").strip()
    allowed_ids = {s.strip() for s in sensors_param.split(",") if s.strip()} if sensors_param else None

    def event_stream():
        q = subscribe_telemetry_stream()
        try:
            yield 'event: connected\ndata: {"status":"ok"}\n\n'
            while True:
                try:
                    event = q.get(timeout=15)
                    readings = event["readings"]
                    if allowed_ids is not None:
                        readings = {k: v for k, v in readings.items() if k in allowed_ids}
                    if not readings:
                        continue
                    payload = json.dumps({"timestamp": event["timestamp"], "readings": readings})
                    yield f"data: {payload}\n\n"
                except queue.Empty:
                    yield ": keepalive\n\n"
        except GeneratorExit:
            pass
        finally:
            unsubscribe_telemetry_stream(q)

    return Response(
        stream_with_context(event_stream()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
    """
    Professional Time-Series API for Sensor History.
    Supports dynamic filtering via query parameters:
    - limit: int (max records, defaults to 100, capped at 2000)
    - start: ISO 8601 timestamp (e.g., 2026-11-14T08:00:00)
    - end: ISO 8601 timestamp (e.g., 2026-11-14T18:00:00)
    """
    # Verify the sensor exists
    sensor = Sensor.query.filter_by(identifier=identifier, is_active=True).first_or_404()

    # Start building the SQLAlchemy query dynamically
    query = SensorReading.query.filter_by(sensor_id=sensor.id)

    # 1. Apply Timestamp Filters if provided by the client
    start_time_str = request.args.get('start')
    end_time_str = request.args.get('end')

    if start_time_str:
        try:
            start_time = datetime.fromisoformat(start_time_str.replace("Z", "+00:00"))
            query = query.filter(SensorReading.timestamp >= start_time)
        except ValueError:
            return jsonify({"status": "error", "message": "Invalid 'start' timestamp format. Use ISO 8601."}), 400

    if end_time_str:
        try:
            end_time = datetime.fromisoformat(end_time_str.replace("Z", "+00:00"))
            query = query.filter(SensorReading.timestamp <= end_time)
        except ValueError:
            return jsonify({"status": "error", "message": "Invalid 'end' timestamp format. Use ISO 8601."}), 400

    # 2. Apply Boundary Limits (Clamp between 1 and 2000 samples to protect memory)
    try:
        samples = int(request.args.get('limit', 100))
        samples = max(1, min(samples, 2000)) 
    except ValueError:
        samples = 100

    # 3. Execute Query with Smart Ordering
    if start_time_str or end_time_str:
        # If searching a specific historical window, fetch chronologically from the start
        readings = query.order_by(SensorReading.timestamp.asc()).limit(samples).all()
    else:
        # If no time specified, fetch the LATEST data, then reverse it so Chart.js plots left-to-right
        readings = query.order_by(SensorReading.timestamp.desc()).limit(samples).all()
        readings.reverse()

    # 4. Serialize for Chart.js
    # Using full date and time since historical queries might span multiple days
    timestamps = [r.timestamp.strftime('%Y-%m-%d %H:%M:%S') for r in readings]
    values = [r.value for r in readings]

    return jsonify({
        "status": "success",
        "sensor_name": sensor.name,
        "unit": sensor.measurement_unit,
        "samples_returned": len(values),
        "timestamps": timestamps,
        "values": values
    }), 200