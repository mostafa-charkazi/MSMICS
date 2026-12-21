from extensions import db
from flask_login import UserMixin
from datetime import datetime


class User(db.Model, UserMixin):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    phone = db.Column(db.String(20), nullable=True)
    password = db.Column(db.String(255), nullable=False) # Will store hashed password

class Sensor(db.Model):
    __tablename__ = 'sensors'
    id = db.Column(db.Integer, primary_key=True)
    identifier = db.Column(db.String(20), unique=True, nullable=False) # e.g., "SNS-01"
    name = db.Column(db.String(100), nullable=False)                   # e.g., "System Voltage"
    bus_interface = db.Column(db.String(10), nullable=False)           # "I2C", "ADC", "DIGITAL", "API"
    address_pin = db.Column(db.Text, nullable=False)                   # Hardware channel or API endpoint URL
    measurement_unit = db.Column(db.String(10))                        # "°C", "LUX", "%RH", "VDC"
    calibration_scale = db.Column(db.Float, default=1.0, server_default='1.0', nullable=False)
    calibration_offset = db.Column(db.Float, default=0.0, server_default='0.0', nullable=False)
    is_active = db.Column(db.Boolean, default=True)

    def apply_calibration(self, raw_value):
        scale = 1.0 if self.calibration_scale is None else float(self.calibration_scale)
        offset = 0.0 if self.calibration_offset is None else float(self.calibration_offset)
        return round(float(raw_value) * scale + offset, 4)

class Actuator(db.Model):
    __tablename__ = 'actuators'
    id = db.Column(db.Integer, primary_key=True)
    identifier = db.Column(db.String(20), unique=True, nullable=False) # e.g., "RELAY_1"
    name = db.Column(db.String(100), nullable=False)                   # e.g., "Cooling Fan"
    channel_type = db.Column(db.String(20), nullable=False)            # "RELAY", "MOSFET"
    current_state = db.Column(db.Boolean, default=False)               # True = ON, False = OFF
    pwm_duty = db.Column(db.Integer, default=100, server_default='100', nullable=False)
    control_mode = db.Column(db.String(10), default='AUTO', server_default='AUTO', nullable=False) # "AUTO" or "MANUAL"


class AutomationRule(db.Model):
    __tablename__ = 'automation_rules'
    id = db.Column(db.Integer, primary_key=True)

    # Meta
    rule_name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(255))
    priority = db.Column(db.String(20), default="NORMAL") # CRITICAL, NORMAL, LOW
    is_active = db.Column(db.Boolean, default=True)

    # IF (Trigger)
    source_sensor_id = db.Column(db.Integer, db.ForeignKey('sensors.id'), nullable=False)
    comparator = db.Column(db.String(5), nullable=False)  # "gt", "lt", "eq", "gte", "lte"
    threshold_value = db.Column(db.Float, nullable=False)
    hysteresis = db.Column(db.Float, default=0.0, server_default='0.0', nullable=False)

    # THEN (Action)
    target_actuator_id = db.Column(db.Integer, db.ForeignKey('actuators.id'), nullable=False)
    target_command = db.Column(db.String(10), nullable=False) # "on", "off"
    target_pwm = db.Column(db.Integer, nullable=True)         # Optional 0-100 % for MOSFET ON

    # Relationships
    sensor = db.relationship('Sensor', backref=db.backref('rules', cascade='all, delete-orphan'))
    actuator = db.relationship('Actuator', backref='rules')

    
class SensorReading(db.Model):
    __tablename__ = 'sensor_readings'
    id = db.Column(db.Integer, primary_key=True)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    sensor_id = db.Column(db.Integer, db.ForeignKey('sensors.id'), nullable=False)
    value = db.Column(db.Float, nullable=False)
    
    sensor = db.relationship('Sensor', backref=db.backref('readings', lazy='dynamic', cascade='all, delete-orphan'))


class ActivityLog(db.Model):
    __tablename__ = 'activity_logs'
    id = db.Column(db.Integer, primary_key=True)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, index=True)
                                                        
    category = db.Column(db.String(50), nullable=False)                 # E.g., "USER_ACTION", "AUTOMATION", "SYSTEM", "HARDWARE_STATE"
    source = db.Column(db.String(100), nullable=False)                  # E.g., "RELAY_01", "HTU-01", "MQTT_BROKER", "Admin"
    message = db.Column(db.String(255), nullable=False)                 # E.g., "Manually engaged via dashboard."
    severity = db.Column(db.String(20), nullable=False, default="INFO") # E.g., "INFO", "SUCCESS", "WARNING", "ALERT"

    

def log_event(category, source, message, severity="INFO"):
    """Helper to quickly write to the Activity Log."""
    new_log = ActivityLog(
        category=category,
        source=source,
        message=message,
        severity=severity
    )
    db.session.add(new_log)
    db.session.commit()