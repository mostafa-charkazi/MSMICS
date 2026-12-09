
#include "sensors.h"
#include <Wire.h>

#define I2C_SDA 8
#define I2C_SCL 7

void setupSensors() {
    Wire.begin(I2C_SDA, I2C_SCL);
    delay(100); 

    // Wake up and flush the internal states of the BH1750 light meter
    Wire.beginTransmission(BH1750_ADDR);
    Wire.write(BH1750_POWER_ON);
    Wire.endTransmission();
    delay(10);

    Wire.beginTransmission(BH1750_ADDR);
    Wire.write(BH1750_RESET);
    Wire.endTransmission();
    delay(10);

    Wire.beginTransmission(BH1750_ADDR);
    Wire.write(BH1750_CONTINUOUS_HIGH_RES_MODE);
    Wire.endTransmission();
    delay(150); // Give the light sensor time to settle its first measurement
    
    Serial.println("Sensors successfully initialized.");
}

float getLightLux() {
    // Request 2-byte raw measurement from BH1750
    uint8_t readBytes = Wire.requestFrom(BH1750_ADDR, (uint8_t)2);
    if (readBytes == 2 && Wire.available() >= 2) {
        uint8_t high = Wire.read();
        uint8_t low  = Wire.read();
        uint16_t raw = (high << 8) | low;
        
        // Convert to physical Lux
        return (float)raw / 1.2f;
    }
    return -1.0f; // Return -1.0 to indicate I2C communication failure
}

float getTemperatureC() {
    // Send a trigger to snap an ADC reading
    Wire.beginTransmission(HTU21D_ADDR);
    Wire.write(HTU21D_TRIGGER_TEMP_MEASURE_NOHOLD);
    Wire.endTransmission();
    
    // 14-bit measurement takes up to 50ms per datasheet
    delay(55); 

    // Request 3 bytes: MSB, LSB, and CRC-8 checksum
    uint8_t readBytes = Wire.requestFrom(HTU21D_ADDR, (uint8_t)3);
    if (readBytes == 3 && Wire.available() >= 3) {
        uint8_t high = Wire.read();
        uint8_t low  = Wire.read();
        uint8_t crc  = Wire.read();

        // Validate data integrity before calculating
        if (!verifyCRC(high, low, crc)) {
            return -99.0f; 
        }

        // Discard the lower 2 bits (status indicators) to keep reading pure
        uint16_t raw = ((high << 8) | low) & 0xFFFC; 
        return -46.85f + (175.72f * ((float)raw / 65536.0f));
    }
    return -99.0f; 
}

float getHumidityRH(float currentTempC) {
    // Send a trigger to snap an ADC reading
    Wire.beginTransmission(HTU21D_ADDR);
    Wire.write(HTU21D_TRIGGER_HUMD_MEASURE_NOHOLD);
    Wire.endTransmission();
    
    // 12-bit humidity conversion takes up to 16ms
    delay(20); 

    // Request 3 bytes: MSB, LSB, and CRC-8 checksum
    uint8_t readBytes = Wire.requestFrom(HTU21D_ADDR, (uint8_t)3);
    if (readBytes == 3 && Wire.available() >= 3) {
        uint8_t high = Wire.read();
        uint8_t low  = Wire.read();
        uint8_t crc  = Wire.read();

        if (!verifyCRC(high, low, crc)) {
            return -1.0f;
        }

        // Calculate actual relative humidity
        uint16_t raw = ((high << 8) | low) & 0xFFFC;
        float rawRh = -6.0f + (125.0f * ((float)raw / 65536.0f));

        // Apply temperature compensation (-0.15 %RH/°C drift from 25°C)
        float compensatedRh = rawRh + (25.0f - currentTempC) * (-0.15f);

        // Clamp physical reading extremes between 0-100% 
        if (compensatedRh < 0.0f)   compensatedRh = 0.0f;
        if (compensatedRh > 100.0f) compensatedRh = 100.0f;
        
        return compensatedRh;
    }
    return -1.0f;
}

// -------------------------------------------------------------
// Helper Function: Checksum Validation
// -------------------------------------------------------------
// Uses HTU21D hardware polynomial: x^8 + x^5 + x^4 + 1 (0x131 -> 0x31)
bool verifyCRC(uint8_t msb, uint8_t lsb, uint8_t checksum) {
    uint8_t data[2] = { msb, lsb };
    uint8_t crc = 0x00;

    for (uint8_t i = 0; i < 2; i++) {
        crc ^= data[i];
        for (uint8_t bit = 8; bit > 0; --bit) {
            if (crc & 0x80) {
                crc = (crc << 1) ^ 0x31;
            } else {
                crc = (crc << 1);
            }
        }
    }
    return (crc == checksum);
}