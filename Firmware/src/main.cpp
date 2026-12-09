#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <sensors.h>

// --- Network Settings ---
const char *ssid = "WIFI-SSID";
const char *password = "WIFI-PASSWORD";
const char *mqtt_server = "BROKER IP";
const int mqtt_port = 1883;
const char *mqtt_user = "USERNAME";
const char *mqtt_password = "PASSWORD";

// --- Hardware Actuator Pins ---
const int MOSFET_1_PIN = 5;
const int MOSFET_2_PIN = 6;
const int RELAY_1_PIN = 10;
const int RELAY_2_PIN = 18;

// --- Dynamic Sensor Architecture ---
struct SensorConfig {
    String id;
    String bus;
    String pin;
};
SensorConfig activeSensors[20]; 
int sensorCount = 0;
unsigned long lastPollTime = 0;

// --- Network Configuration ---
WiFiClient espClient;
PubSubClient mqttClient(espClient);

void connectWiFi();
void connectMQTT();

void mqttCallback(char *topic, byte *payload, unsigned int length) {
    JsonDocument doc; 
    DeserializationError error = deserializeJson(doc, payload, length);
    
    if (error) {
        Serial.print("JSON Parse Error: ");
        Serial.println(error.c_str());
        return;
    }

    // --- 1. CONFIGURATION PAYLOAD ---
    if (strcmp(topic, "voltpulse/config") == 0) {
        sensorCount = 0;
        
        // Target the "sensors" array explicitly
        JsonArray sensorsArray = doc["sensors"];
        
        for (JsonObject elem : sensorsArray) {
            activeSensors[sensorCount].id = elem["id"].as<String>();
            activeSensors[sensorCount].bus = elem["bus"].as<String>();
            activeSensors[sensorCount].pin = elem["pin"].as<String>();
            
            // Dynamically set pinMode for ADCs
            if (activeSensors[sensorCount].bus == "ADC") {
                int pinNum = activeSensors[sensorCount].pin.toInt();
                pinMode(pinNum, INPUT);
            }
            sensorCount++;
        }
        Serial.printf("Hardware Matrix Reconfigured! Loaded %d sensors.\n", sensorCount);
    }
    
    // --- 2. AUTOMATION COMMAND PAYLOAD (The "Flask Brain") ---
    else if (strcmp(topic, "voltpulse/actuators/cmd") == 0) {
        String actuator_id = doc["id"].as<String>();
        int target_state = doc["state"].as<int>(); // 1 for ON, 0 for OFF
        
        Serial.printf("Automation Command -> ID: %s | State: %d\n", actuator_id.c_str(), target_state);

        // Execute physical hardware toggle
        if (actuator_id == "RELAY_1") {
            digitalWrite(RELAY_1_PIN, target_state ? HIGH : LOW);
        } 
        else if (actuator_id == "RELAY_2") {
            digitalWrite(RELAY_2_PIN, target_state ? HIGH : LOW);
        } 
        else if (actuator_id == "MOSFET_1") {
            digitalWrite(MOSFET_1_PIN, target_state ? HIGH : LOW);
        } 
        else if (actuator_id == "MOSFET_2") {
            // digitalWrite(MOSFET_2_PIN, target_state ? HIGH : LOW);
            if (target_state) {
                neopixelWrite(MOSFET_2_PIN, 255, 0, 0);

            } else {
                neopixelWrite(MOSFET_2_PIN, 0, 0, 0);
            }
        }
        else {
            Serial.printf("Unknown actuator ID: %s\n", actuator_id.c_str());
        }
    }
}

void setup() {
    Serial.begin(115200);

    connectWiFi();

    mqttClient.setServer(mqtt_server, mqtt_port);
    mqttClient.setCallback(mqttCallback);
    mqttClient.setBufferSize(1024);

    setupSensors();
}

void loop() {
    if (!mqttClient.connected()) {
        connectMQTT();
    }
    
    // Keeps the listener active for incoming configs and commands
    mqttClient.loop(); 

    // --- DYNAMIC POLLING LOOP ---
    if (millis() - lastPollTime > 1000) {
        
        // ArduinoJson 7 handles memory allocation automatically
        JsonDocument telemetry;

        for (int i = 0; i < sensorCount; i++) {
            
            // 1. Handle ADC
            if (activeSensors[i].bus == "ADC") {
                int pinNum = activeSensors[i].pin.toInt();
                float voltage = analogRead(pinNum) * (3.3 / 4095.0);
                telemetry[activeSensors[i].id] = voltage;
            } 
            
            // 2. Handle I2C (With Virtual Addressing)
            else if (activeSensors[i].bus == "I2C") {
                
                // HTU21D Virtual Channel: Temperature
                if (activeSensors[i].pin == "0x40_T") {
                    telemetry[activeSensors[i].id] = getTemperatureC();
                } 
                // HTU21D Virtual Channel: Humidity
                else if (activeSensors[i].pin == "0x40_H") {
                    float temp = getTemperatureC();
                    telemetry[activeSensors[i].id] = (temp > -40.0f) ? getHumidityRH(temp) : getHumidityRH(25.0f);
                }
                // BH1750 Light Sensor
                else if (activeSensors[i].pin == "0x23") {
                    telemetry[activeSensors[i].id] = getLightLux();
                }
            }
        }

        // Publish dynamic payload to Flask
        char buffer[1024];
        serializeJson(telemetry, buffer);
        mqttClient.publish("voltpulse/telemetry", buffer);
        
        Serial.printf("Published Telemetry: %s\n", buffer);
        
        lastPollTime = millis();
    }
}

void connectWiFi() {
    Serial.print("Connecting to WiFi...");
    WiFi.disconnect(true);
    delay(1000);

    WiFi.mode(WIFI_STA);
    WiFi.begin(ssid, password);

    while (WiFi.status() != WL_CONNECTED) {
        delay(500);
        Serial.print(".");
    }
    Serial.println("\nWiFi Connected!");
}

void connectMQTT() {
    while (!mqttClient.connected()) {
        Serial.print("Connecting to MQTT...");
        String clientId = "MSMICS-ESP32-Node";

        if (mqttClient.connect(clientId.c_str(), mqtt_user, mqtt_password)) {
            Serial.println(" Connected!");
            mqttClient.subscribe("voltpulse/config");
            mqttClient.subscribe("voltpulse/actuators/cmd");
        } else {
            Serial.print(" Failed, rc=");
            Serial.print(mqttClient.state());
            Serial.println(" retrying in 2 seconds");
            delay(2000);
        }
    }
}
