#pragma once
#include <Arduino.h>

// Hardware Addresses
const uint8_t BH1750_ADDR = 0x23;
const uint8_t HTU21D_ADDR = 0x40;

// Opcodes / Register Commands
#define BH1750_POWER_ON                 0x01
#define BH1750_RESET                    0x07
#define BH1750_CONTINUOUS_HIGH_RES_MODE 0x10

#define HTU21D_TRIGGER_TEMP_MEASURE_NOHOLD 0xF3
#define HTU21D_TRIGGER_HUMD_MEASURE_NOHOLD 0xF5

// Function Prototypes
void setupSensors();
float getLightLux();
float getTemperatureC();
float getHumidityRH(float currentTempC = 25.0f);
bool verifyCRC(uint8_t msb, uint8_t lsb, uint8_t checksum);