#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>

#include <sensors.h>
#include "secrets.h"
#include "config.h"

#define MAX_SENSORS          20
#define MQTT_BUFFER_SIZE     1024
#define SENSOR_POLL_INTERVAL 1000
#define WIFI_RETRY_INTERVAL  10000
#define MQTT_RETRY_INTERVAL  5000
#define LED_ACK_DURATION_MS  250

bool RELAY_1_STATUS  = false;
bool RELAY_2_STATUS  = false;
bool MOSFET_1_STATUS = false;
bool MOSFET_2_STATUS = false;
int MOSFET_1_DUTY = 100; // 0-100 %
int MOSFET_2_DUTY = 100; // 0-100 %

struct SensorConfig {
    String id;
    String bus;
    String pin;
};

SensorConfig activeSensors[MAX_SENSORS];
int sensorCount = 0;

WiFiClient espClient;
PubSubClient mqttClient(espClient);

unsigned long lastPollTime    = 0;
unsigned long lastWiFiAttempt = 0;
unsigned long lastMQTTAttempt = 0;
bool wifiStarted = false;

// Status LED state tracking
bool sensorFault          = false;
bool ledAckActive         = false;
unsigned long ledAckUntil = 0;
int lastLedState          = -1;

void setupStatusLED();
void triggerLedAck();
void handleStatusLED();
void setupActuators();
void applyActuators();
void connectWiFi();
void connectMQTT();
void handleWiFi();
void handleMQTT();
void mqttCallback(char *topic, byte *payload, unsigned int length);
void handleSensorConfiguration(JsonDocument &doc);
void handleActuatorCommand(JsonDocument &doc);
bool setActuatorState(const String &actuatorId, bool state, int duty = -1);
void publishTelemetry();

void setupStatusLED() {
    pinMode(STATUS_LED_PIN, OUTPUT);
    digitalWrite(STATUS_LED_PIN, LOW);
    lastLedState = LOW;
}

void triggerLedAck() {
    ledAckActive = true;
    ledAckUntil = millis() + LED_ACK_DURATION_MS;
}

void handleStatusLED() {
    unsigned long now = millis();
    bool ledOn = false;

    if (WiFi.status() != WL_CONNECTED) {
        // Fast blink: 150 ms ON / 150 ms OFF
        ledOn = (now % 300UL) < 150UL;
    } else if (!mqttClient.connected()) {
        // Slow blink: 1000 ms ON / 1000 ms OFF
        ledOn = (now % 2000UL) < 1000UL;
    } else if (ledAckActive) {
        // Brief solid flash when an MQTT config/actuator command arrives
        if ((long)(ledAckUntil - now) > 0) {
            ledOn = true;
        } else {
            ledAckActive = false;
        }
    }

    if (WiFi.status() == WL_CONNECTED && mqttClient.connected() && !ledAckActive) {
        if (sensorFault) {
            // Double-blink: 100 ms ON, 100 ms OFF, 100 ms ON, 1500 ms OFF
            unsigned long phase = now % 1800UL;
            ledOn = (phase < 100UL) || (phase >= 200UL && phase < 300UL);
        } else {
            // Healthy heartbeat: 100 ms blip every 3 seconds
            ledOn = (now % 3000UL) < 100UL;
        }
    }

    int targetLevel = ledOn ? HIGH : LOW;
    if (targetLevel != lastLedState) {
        digitalWrite(STATUS_LED_PIN, targetLevel);
        lastLedState = targetLevel;
    }
}

static void writeMosfetPwm(uint8_t pin, uint8_t channel, bool enabled, int dutyPercent) {
    int clamped = constrain(dutyPercent, 0, 100);
    uint32_t raw = enabled ? (uint32_t)((clamped * 255 + 50) / 100) : 0;
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
    ledcWrite(pin, raw);
#else
    ledcWrite(channel, raw);
#endif
}

void setupActuators() {
    pinMode(RELAY_1_PIN, OUTPUT);
    pinMode(RELAY_2_PIN, OUTPUT);

#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
    ledcAttach(MOSFET_1_PIN, MOSFET_PWM_FREQ, MOSFET_PWM_RES);
    ledcAttach(MOSFET_2_PIN, MOSFET_PWM_FREQ, MOSFET_PWM_RES);
#else
    ledcSetup(MOSFET_1_PWM_CH, MOSFET_PWM_FREQ, MOSFET_PWM_RES);
    ledcAttachPin(MOSFET_1_PIN, MOSFET_1_PWM_CH);
    ledcSetup(MOSFET_2_PWM_CH, MOSFET_PWM_FREQ, MOSFET_PWM_RES);
    ledcAttachPin(MOSFET_2_PIN, MOSFET_2_PWM_CH);
#endif

    RELAY_1_STATUS  = false;
    RELAY_2_STATUS  = false;
    MOSFET_1_STATUS = false;
    MOSFET_2_STATUS = false;
    MOSFET_1_DUTY   = 100;
    MOSFET_2_DUTY   = 100;

    applyActuators();
    Serial.println("Actuators Initialized (200Hz PWM on MOSFETs)!");
}

void applyActuators() {
    // MOSFET: Active HIGH PWM @ 200Hz, RELAY: Active LOW (perfboard test module)
    writeMosfetPwm(MOSFET_1_PIN, MOSFET_1_PWM_CH, MOSFET_1_STATUS, MOSFET_1_DUTY);
    writeMosfetPwm(MOSFET_2_PIN, MOSFET_2_PWM_CH, MOSFET_2_STATUS, MOSFET_2_DUTY);
    digitalWrite(RELAY_1_PIN, RELAY_1_STATUS ? LOW : HIGH);
    digitalWrite(RELAY_2_PIN, RELAY_2_STATUS ? LOW : HIGH);
}

bool setActuatorState(const String &actuatorId, bool state, int duty) {
    if (actuatorId == "RELAY_1") {
        RELAY_1_STATUS = state;
    } else if (actuatorId == "RELAY_2") {
        RELAY_2_STATUS = state;
    } else if (actuatorId == "MOSFET_1") {
        if (duty >= 0) MOSFET_1_DUTY = constrain(duty, 0, 100);
        MOSFET_1_STATUS = state && (MOSFET_1_DUTY > 0);
    } else if (actuatorId == "MOSFET_2") {
        if (duty >= 0) MOSFET_2_DUTY = constrain(duty, 0, 100);
        MOSFET_2_STATUS = state && (MOSFET_2_DUTY > 0);
    } else {
        return false;
    }

    applyActuators();
    return true;
}

void connectWiFi() {
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

    wifiStarted = true;
    lastWiFiAttempt = millis();
    Serial.println("WiFi Connection Started...");
}

void handleWiFi() {
    if (WiFi.status() == WL_CONNECTED) return;

    if (mqttClient.connected()) {
        mqttClient.disconnect();
    }

    unsigned long now = millis();
    if (!wifiStarted || now - lastWiFiAttempt >= WIFI_RETRY_INTERVAL) {
        Serial.println("Reconnecting to WiFi...");
        WiFi.disconnect();
        WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
        wifiStarted = true;
        lastWiFiAttempt = now;
    }
}

void connectMQTT() {
    mqttClient.setServer(MQTT_SERVER, MQTT_PORT);
    mqttClient.setCallback(mqttCallback);
    mqttClient.setBufferSize(MQTT_BUFFER_SIZE);
    mqttClient.setKeepAlive(10);
    mqttClient.setSocketTimeout(2);
}

void handleMQTT() {
    if (WiFi.status() != WL_CONNECTED) return;

    if (mqttClient.connected()) {
        mqttClient.loop();
        return;
    }

    unsigned long now = millis();
    if (now - lastMQTTAttempt < MQTT_RETRY_INTERVAL) return;
    lastMQTTAttempt = now;

    Serial.print("Connecting to MQTT...");
    String clientId = "MSMICS-ESP32-Node";

    // Register retained LWT ("offline") on voltpulse/status (QoS 1)
    if (mqttClient.connect(
            clientId.c_str(),
            MQTT_USER,
            MQTT_PASSWORD,
            "voltpulse/status",
            1,
            true,
            "offline")) {
        Serial.println(" Connected!");
        mqttClient.publish("voltpulse/status", "online", true);
        mqttClient.subscribe("voltpulse/config");
        mqttClient.subscribe("voltpulse/actuators/cmd");
        Serial.println("MQTT Subscriptions Active!");
    } else {
        Serial.print(" Failed, rc=");
        Serial.println(mqttClient.state());
    }
}

void mqttCallback(char *topic, byte *payload, unsigned int length) {
    JsonDocument doc;
    DeserializationError error = deserializeJson(doc, payload, length);

    if (error) {
        Serial.print("JSON Parse Error: ");
        Serial.println(error.c_str());
        return;
    }

    if (strcmp(topic, "voltpulse/config") == 0) {
        handleSensorConfiguration(doc);
    } else if (strcmp(topic, "voltpulse/actuators/cmd") == 0) {
        handleActuatorCommand(doc);
    }
}

void handleSensorConfiguration(JsonDocument &doc) {
    if (!doc["sensors"].is<JsonArray>()) {
        Serial.println("Invalid Sensor Configuration!");
        return;
    }

    JsonArray sensorsArray = doc["sensors"];
    SensorConfig newSensors[MAX_SENSORS];
    int newSensorCount = 0;
    bool usedGpioPins[5] = {false, false, false, false, false};

    for (JsonObject elem : sensorsArray) {
        if (newSensorCount >= MAX_SENSORS) {
            Serial.println("Maximum Sensor Limit Reached!");
            break;
        }

        if (!elem["id"].is<const char*>() || !elem["bus"].is<const char*>() || !elem["pin"].is<const char*>()) {
            Serial.println("Invalid Sensor Entry!");
            continue;
        }

        String id  = elem["id"].as<String>();
        String bus = elem["bus"].as<String>();
        String pin = elem["pin"].as<String>();

        if (id.length() == 0 || (bus != "ADC" && bus != "DIGITAL" && bus != "I2C")) {
            Serial.println("Unsupported Sensor Configuration!");
            continue;
        }

        if (bus == "ADC" || bus == "DIGITAL") {
            int pinNum = pin.toInt();
            if (String(pinNum) != pin || pinNum < 0 || pinNum > 4) {
                Serial.println("Invalid GPIO Pin! Allowed: 0-4");
                continue;
            }
            if (usedGpioPins[pinNum]) {
                Serial.printf("GPIO Pin %d already allocated!\n", pinNum);
                continue;
            }
            usedGpioPins[pinNum] = true;
        } else if (pin != "0x40_T" && pin != "0x40_H" && pin != "0x23") {
            Serial.println("Unsupported I2C Channel!");
            continue;
        }

        newSensors[newSensorCount] = {id, bus, pin};
        newSensorCount++;
    }

    for (int i = 0; i < newSensorCount; i++) {
        activeSensors[i] = newSensors[i];
        if (activeSensors[i].bus == "ADC" || activeSensors[i].bus == "DIGITAL") {
            pinMode(activeSensors[i].pin.toInt(), INPUT);
        }
    }

    sensorCount = newSensorCount;
    sensorFault = false;

    if (doc["actuators"].is<JsonArray>()) {
        for (JsonObject actuator : doc["actuators"].as<JsonArray>()) {
            if (!actuator["id"].is<const char*>() || !actuator["state"].is<int>()) {
                Serial.println("Invalid Actuator Configuration!");
                continue;
            }

            int targetState = actuator["state"].as<int>();
            int targetDuty  = actuator["duty"].is<int>() ? actuator["duty"].as<int>() : -1;
            if ((targetState != 0 && targetState != 1) ||
                !setActuatorState(actuator["id"].as<String>(), targetState == 1, targetDuty)) {
                Serial.println("Unsupported Actuator Configuration!");
            }
        }
    }

    triggerLedAck();
    Serial.printf("Hardware Matrix Reconfigured! Loaded %d sensors.\n", sensorCount);
}

void handleActuatorCommand(JsonDocument &doc) {
    if (!doc["id"].is<const char*>() || !doc["state"].is<int>()) {
        Serial.println("Invalid Actuator Command!");
        return;
    }

    String actuator_id = doc["id"].as<String>();
    int target_state = doc["state"].as<int>();
    int target_duty  = doc["duty"].is<int>() ? doc["duty"].as<int>() : -1;

    if (target_state != 0 && target_state != 1) {
        Serial.println("Invalid Actuator State!");
        return;
    }

    bool state = (target_state == 1);
    Serial.printf("Actuator Command -> ID: %s | State: %d | Duty: %d%%\n",
                  actuator_id.c_str(), target_state, target_duty);

    if (!setActuatorState(actuator_id, state, target_duty)) {
        Serial.printf("Unknown Actuator ID: %s\n", actuator_id.c_str());
        return;
    }

    triggerLedAck();
    Serial.println("Actuator State Updated!");
}

void publishTelemetry() {
    if (!mqttClient.connected() || sensorCount == 0) {
        sensorFault = false;
        return;
    }

    JsonDocument telemetry;
    bool needHTU = false;
    bool needBH1750 = false;
    bool currentCycleFault = false;

    for (int i = 0; i < sensorCount; i++) {
        if (activeSensors[i].bus == "I2C") {
            if (activeSensors[i].pin == "0x40_T" || activeSensors[i].pin == "0x40_H") {
                needHTU = true;
            }
            if (activeSensors[i].pin == "0x23") {
                needBH1750 = true;
            }
        }
    }

    float htuTemperature = -999.0f;
    float htuHumidity = -1.0f;
    if (needHTU) {
        htuTemperature = getTemperatureC();
        if (htuTemperature > -40.0f) {
            htuHumidity = getHumidityRH(htuTemperature);
        }
    }

    float lightLux = needBH1750 ? getLightLux() : -1.0f;

    for (int i = 0; i < sensorCount; i++) {
        if (activeSensors[i].bus == "ADC") {
            int pinNum = activeSensors[i].pin.toInt();
            telemetry[activeSensors[i].id] = analogRead(pinNum) * (3.3f / 4095.0f);
        } else if (activeSensors[i].bus == "DIGITAL") {
            int pinNum = activeSensors[i].pin.toInt();
            telemetry[activeSensors[i].id] = digitalRead(pinNum);
        } else if (activeSensors[i].bus == "I2C") {
            String pin = activeSensors[i].pin;

            if (pin == "0x40_T") {
                if (htuTemperature > -40.0f) {
                    telemetry[activeSensors[i].id] = htuTemperature;
                } else {
                    telemetry[activeSensors[i].id] = nullptr;
                    currentCycleFault = true;
                }
            } else if (pin == "0x40_H") {
                if (htuHumidity >= 0.0f) {
                    telemetry[activeSensors[i].id] = htuHumidity;
                } else {
                    telemetry[activeSensors[i].id] = nullptr;
                    currentCycleFault = true;
                }
            } else if (pin == "0x23") {
                if (lightLux >= 0.0f) {
                    telemetry[activeSensors[i].id] = lightLux;
                } else {
                    telemetry[activeSensors[i].id] = nullptr;
                    currentCycleFault = true;
                }
            }
        }
    }

    sensorFault = currentCycleFault;

    char buffer[MQTT_BUFFER_SIZE];
    size_t payloadSize = serializeJson(telemetry, buffer, sizeof(buffer));

    if (payloadSize == 0 || payloadSize >= sizeof(buffer)) {
        Serial.println("Telemetry Serialization Failed!");
        return;
    }

    if (mqttClient.publish("voltpulse/telemetry", buffer)) {
        Serial.printf("Published Telemetry: %s\n", buffer);
    } else {
        Serial.println("Telemetry Publish Failed!");
    }
}

void setup() {
    Serial.begin(115200);
    delay(500);

    Serial.println("\n================================");
    Serial.println(" MSMICS ESP32 Controller");
    Serial.println("================================");

    setupStatusLED();
    setupActuators();
    setupSensors();
    connectMQTT();
    connectWiFi();

    Serial.println("System Initialization Complete!");
}

void loop() {
    handleStatusLED();
    handleWiFi();
    handleMQTT();

    unsigned long now = millis();
    if (now - lastPollTime >= SENSOR_POLL_INTERVAL) {
        if (mqttClient.connected()) {
            publishTelemetry();
        }
        lastPollTime = now;
    }
}
