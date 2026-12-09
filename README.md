# MSMICS
### Multi-Sensor Monitoring and Intelligent Control System

MSMICS is my bachelor's thesis project in Electrical Engineering.

The project aims to design and implement a multi-sensor platform for monitoring, data logging, and intelligent control using an ESP32-based hardware system and a Flask web application.

## Project Components

- **Hardware:** Custom PCB design, schematics, and manufacturing files.
- **Firmware:** ESP32 firmware for sensor acquisition, data processing, and control.
- **Web Application:** Flask-based application for monitoring, configuration, and data visualization.
- **Simulation:** Circuit simulations of selected hardware subsystems (actuator drivers and power supply stages).
- **Documentation:** Project documentation, schematics, simulation reports, and technical references.

## Repository Structure

- `Hardware/` — PCB and schematic design files.
- `Firmware/` — ESP32 firmware.
- `Software/` — Flask web application.
- `Simulation/` — Simulation models and related files (`Actuators/` and `Power/`).
- `Documentation/` — Project documentation, PDF schematics, simulation reports, and images.

## PCB Design

### Front View

![MSMICS PCB Front View](Documentation/Images/PCB_Front.png)

### Back View

![MSMICS PCB Back View](Documentation/Images/PCB_Back.png)

## Circuit Schematics & Simulations

### Schematics & Simulation Reports
- **Main System Schematic:** [View Main Schematic (PDF)](Documentation/Schematic.pdf)
- **MOSFET Driver Stage Simulation Result:** [View MOSFET Driver Simulation Result (PDF)](Documentation/MOSFET_Driver.pdf)
- **Relay Driver Stage Simulation Result:** [View Relay Driver Simulation Result (PDF)](Documentation/RELAY_Driver.pdf)
- **Power Stage Simulation Result:** [View Power Supply Simulation Result (PDF)](Documentation/Power_Simulation.pdf)

### Simulation Source Files
- **MOSFET Driver Simulation:** [`Simulation/Actuators/MOSFET_Driver.pdsprj`](Simulation/Actuators/MOSFET_Driver.pdsprj) (Proteus Design Suite)
- **Relay Driver Simulation:** [`Simulation/Actuators/RELAY_Driver.pdsprj`](Simulation/Actuators/RELAY_Driver.pdsprj) (Proteus Design Suite)
- **LM2596-5.0 Buck Converter Simulation:** [`Simulation/Power/LM2596_Simulation.asc`](Simulation/Power/LM2596_Simulation.asc) (LTspice)
- **Complete Power Stage Simulation (LM2596-5.0 & AMS1117-3.3):** [`Simulation/Power/LM2596_AMS1117_Simulation.asc`](Simulation/Power/LM2596_AMS1117_Simulation.asc) (LTspice)
```[cite: 4]
