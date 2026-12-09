import json
from extensions import db, mqtt
from models import Sensor, SensorReading, Actuator, AutomationRule, log_event

@mqtt.on_connect()
def handle_connect(client, userdata, flags, rc):
    if rc == 0:
        print("✅ Successfully connected to Mosquitto MQTT Broker!")
        mqtt.subscribe('voltpulse/telemetry')
        publish_hardware_config()
    else:
        print(f"❌ Failed to connect to MQTT broker. Return code: {rc}")

def publish_hardware_config():
    """
    Queries the database for physical sensors and actuators, 
    and publishes the combined layout to MQTT.
    """
    if not hasattr(mqtt, 'app') or mqtt.app is None:
        return
        
    with mqtt.app.app_context():
        hardware_sensors = Sensor.query.filter(Sensor.bus_interface != 'API', Sensor.is_active == True).all()
        actuators = Actuator.query.all()
        
        config_payload = {"sensors": [], "actuators": []}
        
        for s in hardware_sensors:
            config_payload["sensors"].append({
                "id": s.identifier, "bus": s.bus_interface, "pin": s.address_pin
            })
            
        for a in actuators:
            config_payload["actuators"].append({
                "id": a.identifier, "type": a.channel_type, "state": 1 if a.current_state else 0
            })
        
        payload_str = json.dumps(config_payload)
        print(f"📡 Broadcasting to MQTT: {payload_str}")
        mqtt.publish('voltpulse/config', payload_str, retain=True)


@mqtt.on_topic('voltpulse/telemetry')
def handle_telemetry(client, userdata, message):
    """
    Intercepts live telemetry from the ESP32, logs readings to the database,
    and processes active automation rules.
    """
    payload = message.payload.decode('utf-8')
    print(f"\n📥 MQTT RECV [{message.topic}]: {payload}")
    
    if not hasattr(mqtt, 'app') or mqtt.app is None:
        print("❌ ERROR: App context missing from MQTT.")
        return
        
    with mqtt.app.app_context():
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            print("❌ ERROR: Incoming telemetry is not valid JSON.")
            return

        # --- 1. INGEST TELEMETRY & SAVE READINGS ---
        saved_count = 0
        for identifier, value in data.items():
            if value is None or value == "--":
                continue
                
            sensor = Sensor.query.filter_by(identifier=identifier, is_active=True).first()
            if sensor:
                try:
                    new_reading = SensorReading(sensor_id=sensor.id, value=float(value))
                    db.session.add(new_reading)
                    saved_count += 1
                except Exception as e:
                    print(f"❌ DB Error for {identifier}: {e}")
        
        db.session.commit()
        
        if saved_count > 0:
            print(f"💾 Committed {saved_count} sensor readings to the database.")

        # --- 2. EVALUATE AUTOMATION RULES ---
        active_rules = AutomationRule.query.filter_by(is_active=True).all()
        
        for rule in active_rules:
            if not rule.sensor:
                continue
                
            sensor_id_str = rule.sensor.identifier 
            current_val = data.get(sensor_id_str)
            
            if current_val is None or current_val == "--":
                continue
                
            current_val = float(current_val)
            condition_met = False
            
            # Normalize the comparator string to handle both symbols and HTML text
            comp = str(rule.comparator).strip().lower()
            
            if comp in ['>', 'gt']: 
                condition_met = current_val > rule.threshold_value
            elif comp in ['<', 'lt']: 
                condition_met = current_val < rule.threshold_value
            elif comp in ['>=', 'gte']: 
                condition_met = current_val >= rule.threshold_value
            elif comp in ['<=', 'lte']: 
                condition_met = current_val <= rule.threshold_value
            elif comp in ['==', 'eq']: 
                condition_met = current_val == rule.threshold_value

            # Watch the logic calculate in real-time
            print(f"🔍 Rule '{rule.rule_name}': {sensor_id_str} is {current_val} {comp} {rule.threshold_value} -> Met: {condition_met}")

            # --- 3. TRIGGER HARDWARE ---
            if condition_met:
                actuator = rule.actuator 
                if not actuator:
                    continue
                    
                target_state_bool = str(rule.target_command).upper() in ['ON', '1', 'ENGAGE', 'TRUE']
                
                print(f"⚙️ Action check: {actuator.identifier} | Current: {actuator.current_state} | Target: {target_state_bool}")
                
                # CRITICAL: Prevent MQTT Loop Spamming
                if actuator.current_state != target_state_bool:
                    print(f"⚡ Executing State Change for {actuator.identifier}!")
                    actuator.current_state = target_state_bool
                    db.session.commit()
                    
                    state_str = "ENGAGED" if target_state_bool else "DISENGAGED"
                    
                    log_event(
                        category="AUTOMATION",
                        source=rule.rule_name,
                        message=f"Triggered {actuator.identifier} ({state_str}). Condition met: {current_val} {rule.comparator} {rule.threshold_value}.",
                        severity="SUCCESS"
                    )
                    
                    cmd_payload = {"id": actuator.identifier, "state": 1 if target_state_bool else 0}
                    mqtt.publish('voltpulse/actuators/cmd', json.dumps(cmd_payload))
                else:
                    print(f"⏸️ Skipped: {actuator.identifier} is already in the target state.")