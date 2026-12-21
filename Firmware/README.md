### LED State Summary

| Priority | State | Pattern |
| :--- | :--- | :--- |
| 1 | Wi-Fi Disconnected | Fast blink (150 ms ON / 150 ms OFF) |
| 2 | MQTT Disconnected | Slow blink (1 s ON / 1 s OFF) |
| 3 | MQTT Command / Config Received | Immediate 250 ms confirmation flash |
| 4 | I²C Sensor Fault | Double-blink (two 100 ms flashes, 1.5 s pause) |
| 5 | Online & Healthy | Heartbeat (100 ms blip every 3 s) |