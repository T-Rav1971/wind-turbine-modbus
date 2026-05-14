# Wind Turbine Modbus TCP Simulator & Collector

A Python implementation of a wind turbine RTU (Remote Terminal Unit) Modbus TCP server and a SCADA-style data collector. Built to demonstrate OT protocol fluency, real-world SCADA data modeling, and the foundation for cloud IoT integration with AWS IoT Core and AWS IoT SiteWise.

---

## Background

In utility-scale wind farms, turbine controllers and site UCCs (Unit Control Computers) expose telemetry via Modbus TCP to SCADA front-end processors. This data is then forwarded to central historians (e.g. OSIsoft PI) via OPC DA.

This project simulates that southbound layer — a turbine RTU running as a Modbus TCP server — and implements a collector that mirrors how a site UCC polls field devices. It forms the foundation for Project that does SCADA to AWS IoT Core pipeline in this series.

---

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                   Wind farm site LAN                    │
│                                                         │
│  turbine_simulator.py          turbine_collector.py     │
│  ┌─────────────────────┐       ┌──────────────────────┐ │
│  │ Modbus TCP Server   │       │ Modbus TCP Client    │ │
│  │ (fake turbine RTU)  │◄─────►│ (site UCC / poller)  │ │
│  │                     │       │                      │ │
│  │ Holding registers:  │       │ Decodes registers    │ │
│  │  wind speed         │       │ Writes:              │ │
│  │  rotor RPM          │       │  data/telemetry.csv  │ │
│  │  active power       │       │  data/latest.json    │ │
│  │  grid voltage/freq  │       │                      │ │
│  │  temperatures       │       │ Auto-reconnects on   │ │
│  │  alarms / state     │       │ connection loss       │ │
│  └─────────────────────┘       └──────────────────────┘ │
└─────────────────────────────────────────────────────────┘
                                          │
                                          ▼
                               (Project NeXt) AWS IoT Core
                               → MQTT → SiteWise / PI
```

---

## Register Map

| Register | Tag | Scale | Unit | Description |
|---|---|---|---|---|
| 0 | wind_speed_ms | x0.1 | m/s | Wind speed at hub height |
| 1 | rotor_rpm | x0.1 | RPM | Rotor rotational speed |
| 2 | active_power_kw | x0.1 | kW | Active power output |
| 3 | grid_voltage_v | x0.1 | V | Grid voltage (line-to-line) |
| 4 | grid_frequency_hz | x0.01 | Hz | Grid frequency |
| 5 | nacelle_temp_c | x0.1 | °C | Nacelle internal temperature |
| 6 | gearbox_temp_c | x0.1 | °C | Gearbox oil temperature |
| 7 | alarm_bitmap | x1 | — | Alarm status (see below) |
| 8 | turbine_state | x1 | — | State enum (see below) |
| 9 | total_energy_mwh | x1 | MWh | Cumulative energy generated |

### Alarm Bitmap (Register 7)
| Bit | Alarm |
|---|---|
| 0 | High vibration |
| 1 | Gearbox overtemperature |
| 2 | Grid fault |
| 3 | Emergency stop active |

### Turbine State (Register 8)
| Value | State |
|---|---|
| 0 | Stopped |
| 1 | Starting |
| 2 | Running |
| 3 | Curtailed |
| 4 | Fault |

---

## Quick Start

### 1. Clone and install dependencies
```bash
git clone https://github.com/T-Rav1971/wind-turbine-modbus.git
cd wind-turbine-modbus
pip install -r requirements.txt
```

### 2. Start the turbine simulator (Terminal 1)
```bash
python simulator/turbine_simulator.py
```
The simulator listens on `localhost:5020` and updates registers every second with realistic wind speed, power curve, and temperature physics.

### 3. Start the collector (Terminal 2)
```bash
python collector/turbine_collector.py
```
The collector polls every 5 seconds and writes to `data/telemetry.csv` and `data/latest.json`.

### 4. Point at a real device (optional)
```bash
python collector/turbine_collector.py --host 192.168.1.100 --port 502 --slave 1 --turbine-id WTG-007
```

---

## Example Output

**Simulator terminal:**
```
10:42:01 [SIMULATOR] Wind=9.3m/s  Power=1247kW  GearboxTemp=56.2°C  State=2  Alarms=0000
10:42:02 [SIMULATOR] Wind=9.1m/s  Power=1198kW  GearboxTemp=56.4°C  State=2  Alarms=0000
```

**Collector terminal:**
```
10:42:01 [COLLECTOR] [WTG-001] State=Running     Wind=9.3m/s  Power=1247kW  GearboxTemp=56.2°C  Alarms=None
10:42:06 [COLLECTOR] [WTG-001] State=Running     Wind=9.1m/s  Power=1198kW  GearboxTemp=56.4°C  Alarms=None
```

**data/latest.json:**
```json
{
  "timestamp_utc": "2025-05-14T10:42:06+00:00",
  "turbine_id": "WTG-001",
  "wind_speed_ms": 9.1,
  "rotor_rpm": 12.1,
  "active_power_kw": 1198.0,
  "grid_voltage_v": 375.2,
  "grid_frequency_hz": 60.01,
  "nacelle_temp_c": 26.2,
  "gearbox_temp_c": 56.4,
  "alarm_bitmap": 0,
  "turbine_state": 2,
  "total_energy_mwh": 14,
  "active_alarms": [],
  "state_label": "Running"
}
```

---

## Real-World Context

This project mirrors the southbound layer of a utility SCADA stack:

- **Modbus TCP** is the dominant protocol for wind turbine RTUs and inverter controllers
- **Register scaling** (raw integer × scale factor) is standard practice — always check the device's register map
- **Alarm bitmaps** are how SCADA systems encode multiple discrete alarms in a single register
- **Auto-reconnect logic** in the collector mirrors production-grade UCC polling behaviour — field devices drop off and reconnect constantly
- In production, the collector output would feed an **OPC DA/UA server** (e.g. Kepware) which forwards to a **central historian** (e.g. OSIsoft PI) via the SCADA WAN

---

## Project Series

| Project | Description | Status |
|---|---|---|
| **1 — This repo** | Modbus TCP simulator + SCADA collector | ✅ Complete |
| 2 — AWS IoT pipeline | Publish telemetry to AWS IoT Core → SiteWise | 🔧 In progress |
| 3 — Anomaly detector | ML-based gearbox fault detection on live telemetry | 📋 Planned |

---

## Technologies

- **Python 3.10+**
- **pymodbus 3.7** — Modbus TCP client and server
- **Modbus TCP** (IEC 61158) — industrial field device protocol
- **CSV / JSON** — structured telemetry logging

---

## Author - Travers Kiley

OT Network Engineer specialising in renewable energy SCADA systems, OT/IT convergence, and AWS IoT integration. 

