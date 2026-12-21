
#ifndef CONFIG_H
#define CONFIG_H

// Hardware
constexpr uint8_t I2C_SDA = 8;
constexpr uint8_t I2C_SCL = 7;
constexpr uint8_t MOSFET_1_PIN = 5;
constexpr uint8_t MOSFET_2_PIN = 6;
constexpr uint8_t RELAY_1_PIN = 10;
constexpr uint8_t RELAY_2_PIN = 18;
constexpr uint8_t STATUS_LED_PIN = 19;

// 200 Hz PWM (safe switching loss for LTV-817S + IRFZ44N)
constexpr uint32_t MOSFET_PWM_FREQ = 200; // Hz
constexpr uint8_t  MOSFET_PWM_RES  = 8;   // 0-255
constexpr uint8_t  MOSFET_1_PWM_CH = 0;   // Arduino-ESP32 core 2.x
constexpr uint8_t  MOSFET_2_PWM_CH = 1;

#endif
  