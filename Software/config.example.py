import os

# Get the absolute path of the directory this file is in
BASE_DIR = os.path.abspath(os.path.dirname(__file__))

class Config:
    # Security Key
    SECRET_KEY = os.environ.get('SECRET_KEY')
    HOST = "127.0.0.1"
    PORT = 5000
    DEBUG = True
    
    # Database Configuration
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL', f"sqlite:///{os.path.join(BASE_DIR, 'msmics.db')}")
    SQLALCHEMY_TRACK_MODIFICATIONS = False


    # --- MQTT CONFIGURATION ---
    MQTT_BROKER_URL = 'Broker IP';
    MQTT_USERNAME = "USERNAME"
    MQTT_PASSWORD = "PASSWORD"
    MQTT_BROKER_PORT = 1883
    MQTT_KEEPALIVE = 5
    MQTT_TLS_ENABLED = False

    # External API Integrations (For Test ONlY)
    EXTERNAL_API_TIMEOUT = int(os.environ.get('API_TIMEOUT', 3))
    TEHRAN_AQI_URL = "https://air.tehran.ir/DesktopModules/AirService/Api/Air/AQINow"