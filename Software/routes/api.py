import json
from flask import Blueprint, jsonify, current_app, request
from flask_login import login_required
import requests

from mqtt_handler import publish_hardware_config
from extensions import mqtt
from models import db, Sensor, SensorReading, Actuator, AutomationRule, ActivityLog, log_event

api_bp = Blueprint("api", __name__)

@api_bp.route("/telemetry/<identifier>")
@login_required
def get_sensor_telemetry(identifier):
    sensor = Sensor.query.filter_by(identifier=identifier, is_active=True).first_or_404()

    if sensor.bus_interface == 'API':
        try:
            response = requests.get(sensor.address_pin, timeout=3)
            if response.ok:
                try:
                    val = float(response.json())
                except ValueError:
                    val = float(response.text.strip('" '))
                return jsonify({"value": val})
        except Exception:
            return jsonify({"value": "--"})
    else:
        latest = SensorReading.query.filter_by(sensor_id=sensor.id)\
                                    .order_by(SensorReading.timestamp.desc())\
                                    .first()
        return jsonify({"value": latest.value if latest else "--"})


# --- SENSORS ---
@api_bp.route('/sensors/add', methods=['POST'])
@login_required
def add_sensor():
    data = request.json
    
    identifier = data.get('identifier')
    bus = data.get('bus_interface')
    pin = str(data.get('address_pin')).strip()
    
    # 1. Check for duplicate identifier
    if Sensor.query.filter_by(identifier=identifier).first():
        return jsonify({"status": "error", "message": "A sensor with this Identifier already exists."}), 409

    # 2. Check for System Reserved Pins
    RESERVED_PINS = ['5', '6', '10', '18', '7', '8']
    if bus == 'ADC' and pin in RESERVED_PINS:
        return jsonify({
            "status": "error", 
            "message": f"Pin {pin} is locked. It is reserved for system Actuators or I2C."
        }), 409

    # 3. Check for Hardware Pin Collisions
    # Prevents assigning the same ADC pin or exact I2C virtual channel twice
    if bus != 'API':
        conflict = Sensor.query.filter_by(bus_interface=bus, address_pin=pin).first()
        if conflict:
            return jsonify({
                "status": "error", 
                "message": f"Conflict: {bus} Address/Pin '{pin}' is already allocated to '{conflict.identifier}'."
            }), 409

    # --- SAVE NEW SENSOR ---
    new_sensor = Sensor(
        identifier=identifier,
        name=data.get('name'),
        bus_interface=bus,
        address_pin=pin,
        measurement_unit=data.get('measurement_unit'),
        is_active=True
    )
    
    db.session.add(new_sensor)
    db.session.commit()

    log_event("CONFIG", new_sensor.identifier, f"New transducer provisioned: {new_sensor.name}", "INFO")
    publish_hardware_config()
    
    return jsonify({"status": "success", "message": "Transducer provisioned successfully."}), 200


@api_bp.route('/sensors/<int:sensor_id>/edit', methods=['POST'])
@login_required
def edit_sensor(sensor_id):
    sensor = Sensor.query.get_or_404(sensor_id)
    data = request.json
    
    identifier = data.get('identifier')
    bus = data.get('bus_interface')
    pin = str(data.get('address_pin')).strip()
    
    # 1. Check if identifier is being changed to an existing one
    id_overlap = Sensor.query.filter(Sensor.id != sensor_id, Sensor.identifier == identifier).first()
    if id_overlap:
        return jsonify({"status": "error", "message": "Identifier is already in use by another sensor."}), 409

    # 2. Check for System Reserved Pins
    RESERVED_PINS = ['5', '6', '10', '18', '7', '8']
    if bus == 'ADC' and pin in RESERVED_PINS:
        return jsonify({
            "status": "error", 
            "message": f"Pin {pin} is locked. It is reserved for system Actuators or I2C."
        }), 409

    # 3. Check for Hardware Pin Collisions (excluding itself)
    if bus != 'API':
        pin_overlap = Sensor.query.filter(Sensor.id != sensor_id, Sensor.bus_interface == bus, Sensor.address_pin == pin).first()
        if pin_overlap:
            return jsonify({
                "status": "error", 
                "message": f"Conflict: {bus} Address/Pin '{pin}' is already allocated to '{pin_overlap.identifier}'."
            }), 409

    # --- UPDATE SENSOR ---
    sensor.identifier = identifier
    sensor.name = data.get('name')
    sensor.bus_interface = bus
    sensor.address_pin = pin
    sensor.measurement_unit = data.get('measurement_unit')
    
    db.session.commit()

    log_event("CONFIG", sensor.identifier, "Transducer firmware/settings updated.", "INFO")
    publish_hardware_config()
    
    return jsonify({"status": "success", "message": "Transducer firmware updated."}), 200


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
    actuators_list = Actuator.query.all()
    actuators_data = [{
        "id": a.id,
        "identifier": a.identifier,
        "name": a.name,
        "channel_type": a.channel_type,
        "current_state": a.current_state
    } for a in actuators_list]
        
    return jsonify({"actuators": actuators_data})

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

@api_bp.route('/actuators/<int:act_id>/toggle', methods=['POST'])
@login_required
def toggle_actuator(act_id):
    act = Actuator.query.get_or_404(act_id)
    data = request.json
    
    act.current_state = data.get('current_state', False)
    db.session.commit()

    state_str = "ENGAGED" if act.current_state else "DISENGAGED"
    
    # 1. Audit Archive Logging
    log_event(
        category="USER_ACTION",
        source=act.identifier,
        message=f"Manual override via Control Center. State set to {state_str}.",
        severity="INFO"
    )
    
    # 2. Transmit to ESP32 Hardware
    cmd_payload = {
        "id": act.identifier,
        "state": 1 if act.current_state else 0
    }
    mqtt.publish('voltpulse/actuators/cmd', json.dumps(cmd_payload))

    return jsonify({"status": "success", "message": f"Hardware channel {state_str}."}), 200


# --- AUTOMATION RULES ---
@api_bp.route('/rules/add', methods=['POST'])
@login_required
def add_rule():
    data = request.json
    source_sensor_id = data.get('source_sensor')
    target_actuator_id = data.get('target_actuator')
    
    # 1. Exact Duplicate Check ONLY
    duplicate = AutomationRule.query.filter_by(
        source_sensor_id=source_sensor_id,
        comparator=data.get('comparator'),
        threshold_value=float(data.get('threshold_value')),
        target_actuator_id=target_actuator_id
    ).first()
    
    if duplicate:
        return jsonify({"status": "error", "message": "Conflict: An identical rule condition already exists for this actuator."}), 409

    new_rule = AutomationRule(
        rule_name=data.get('rule_name'),
        description=data.get('rule_desc'),
        priority=data.get('priority'),
        source_sensor_id=source_sensor_id,
        comparator=data.get('comparator'),
        threshold_value=float(data.get('threshold_value')),
        target_actuator_id=target_actuator_id,
        target_command=data.get('target_command'),
        is_active=True
    )
    
    db.session.add(new_rule)
    db.session.commit()
    
    log_event("CONFIG", new_rule.rule_name, "New automation rule deployed.", "SUCCESS")
    return jsonify({"status": "success", "message": "Rule successfully deployed to hardware loop!"}), 200

@api_bp.route('/rules/<int:rule_id>/edit', methods=['POST'])
@login_required
def edit_rule(rule_id):
    rule = AutomationRule.query.get_or_404(rule_id)
    data = request.json

    source_sensor_id = int(data.get('source_sensor'))
    target_actuator_id = int(data.get('target_actuator'))

    # 1. Exact Duplicate Check ONLY (excluding the current rule being edited)
    duplicate = AutomationRule.query.filter(
        AutomationRule.id != rule_id,
        AutomationRule.source_sensor_id == source_sensor_id,
        AutomationRule.comparator == data.get('comparator'),
        AutomationRule.threshold_value == float(data.get('threshold_value')),
        AutomationRule.target_actuator_id == target_actuator_id
    ).first()

    if duplicate:
        return jsonify({"status": "error", "message": "Conflict: An identical rule condition already exists for this actuator."}), 409

    rule.rule_name = data.get('rule_name')
    rule.description = data.get('rule_desc')
    rule.priority = data.get('priority')
    rule.source_sensor_id = source_sensor_id
    rule.comparator = data.get('comparator')
    rule.threshold_value = float(data.get('threshold_value'))
    rule.target_actuator_id = target_actuator_id
    rule.target_command = data.get('target_command')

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


@api_bp.route("/history/<identifier>")
@login_required
def get_sensor_history(identifier):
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