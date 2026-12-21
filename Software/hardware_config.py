MAX_HARDWARE_SENSORS = 20

HARDWARE_BUSES = ("ADC", "DIGITAL", "I2C")
GPIO_BUSES = ("ADC", "DIGITAL")

SUPPORTED_ADC_PINS = frozenset(("0", "1", "2", "3", "4"))
SUPPORTED_DIGITAL_PINS = frozenset(("0", "1", "2", "3", "4"))
SUPPORTED_I2C_CHANNELS = frozenset(("0x40_T", "0x40_H", "0x23"))


def is_supported_hardware_sensor(bus, address_pin):
    if bus == "ADC":
        return address_pin in SUPPORTED_ADC_PINS
    if bus == "DIGITAL":
        return address_pin in SUPPORTED_DIGITAL_PINS
    if bus == "I2C":
        return address_pin in SUPPORTED_I2C_CHANNELS
    return False