# setup_db.py
from app import app
from extensions import db
from models import User, Sensor, Actuator
from werkzeug.security import generate_password_hash

with app.app_context():
    db.create_all()
    
    # 1. Seed Admin User
    if not User.query.first():
        admin = User(
            username="admin",
            email="admin@lab.volt.internal",
            phone="555-0199",
            password=generate_password_hash("YourSecurePassword123!")
        )
        db.session.add(admin)
        print("Admin user created successfully.")

    # 2. Seed Default Sensors
    if not Sensor.query.first():
        default_sensors = [
            Sensor(identifier="SNS-01", name="System Voltage", bus_interface="ADC", address_pin="ADC_CH0", measurement_unit="VDC"),
            Sensor(identifier="SNS-02", name="Temperature", bus_interface="I2C", address_pin="0x76", measurement_unit="°C"),
            Sensor(identifier="SNS-03", name="Humidity", bus_interface="I2C", address_pin="0x44", measurement_unit="%RH"),
            Sensor(identifier="SNS-04", name="Light Sensor", bus_interface="I2C", address_pin="0x88", measurement_unit="LUX"),
            Sensor(identifier="SNS-05", name="Air Quality", bus_interface="API", address_pin="https://air.tehran.ir/DesktopModules/TehranWeather/Api/Weather/AQINow", measurement_unit="AQI")
        ]
        db.session.add_all(default_sensors)
        print("Default sensors provisioned.")

    # 3. Seed Default Actuators
    if not Actuator.query.first():
        default_actuators = [
            Actuator(identifier="RELAY_1", name="Cooling Fan", channel_type="RELAY"),
            Actuator(identifier="RELAY_2", name="AC Lamp", channel_type="RELAY"),
            Actuator(identifier="MOSFET_1", name="DC Motor", channel_type="MOSFET"),
            Actuator(identifier="MOSFET_2", name="DC Intake", channel_type="MOSFET")
        ]
        db.session.add_all(default_actuators)
        print("Default actuators provisioned.")

    # Commit all changes
    db.session.commit()
    print("Database setup complete.")