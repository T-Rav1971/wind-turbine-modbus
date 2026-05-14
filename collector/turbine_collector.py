"""
turbine_collector.py
--------------------
Polls the wind turbine Modbus TCP simulator (or a real RTU) and logs
decoded telemetry to:
  - data/telemetry.csv   (append mode — survives restarts)
  - data/latest.json     (always contains the most recent reading)

This mirrors how a real site UCC would poll field devices and forward
data to a central SCADA historian (e.g. OSIsoft PI via OPC DA).

Usage:
    python collector/turbine_collector.py
    python collector/turbine_collector.py --host 192.168.1.100 --port 502 --slave 1
"""

import csv
import json
import time
import logging
import argparse
import os
from datetime import datetime, timezone
from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusException

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [COLLECTOR] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

# --- Register map (matches simulator) ---
REGISTER_MAP = [
    {"index": 0, "tag": "wind_speed_ms",      "scale": 0.1,   "unit": "m/s",  "desc": "Wind speed"},
    {"index": 1, "tag": "rotor_rpm",          "scale": 0.1,   "unit": "RPM",  "desc": "Rotor RPM"},
    {"index": 2, "tag": "active_power_kw",    "scale": 0.1,   "unit": "kW",   "desc": "Active power output"},
    {"index": 3, "tag": "grid_voltage_v",     "scale": 0.1,   "unit": "V",    "desc": "Grid voltage L-L"},
    {"index": 4, "tag": "grid_frequency_hz",  "scale": 0.01,  "unit": "Hz",   "desc": "Grid frequency"},
    {"index": 5, "tag": "nacelle_temp_c",     "scale": 0.1,   "unit": "degC", "desc": "Nacelle temperature"},
    {"index": 6, "tag": "gearbox_temp_c",     "scale": 0.1,   "unit": "degC", "desc": "Gearbox temperature"},
    {"index": 7, "tag": "alarm_bitmap",       "scale": 1,     "unit": "",     "desc": "Alarm status bitmap"},
    {"index": 8, "tag": "turbine_state",      "scale": 1,     "unit": "",     "desc": "Turbine state enum"},
    {"index": 9, "tag": "total_energy_mwh",   "scale": 1,     "unit": "MWh",  "desc": "Total energy generated"},
]

TURBINE_STATES = {0: "Stopped", 1: "Starting", 2: "Running", 3: "Curtailed", 4: "Fault"}

ALARM_BITS = {
    0: "High vibration",
    1: "Gearbox overtemp",
    2: "Grid fault",
    3: "Emergency stop",
}

CSV_PATH     = "data/telemetry.csv"
JSON_PATH    = "data/latest.json"
CSV_HEADERS  = ["timestamp_utc", "turbine_id"] + [r["tag"] for r in REGISTER_MAP] + ["active_alarms", "state_label"]


def decode_alarms(bitmap: int) -> list:
    """Return list of active alarm strings from bitmap."""
    return [label for bit, label in ALARM_BITS.items() if bitmap & (1 << bit)]


def poll_turbine(client: ModbusTcpClient, slave_id: int, turbine_id: str) -> dict | None:
    """Read all holding registers and return decoded telemetry dict."""
    try:
        result = client.read_holding_registers(address=0, count=10, slave=slave_id)
    except ModbusException as e:
        log.error(f"Modbus exception: {e}")
        return None

    if result.isError():
        log.error(f"Modbus read error: {result}")
        return None

    raw = result.registers
    record = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "turbine_id":    turbine_id,
    }

    for reg in REGISTER_MAP:
        raw_val = raw[reg["index"]]
        record[reg["tag"]] = round(raw_val * reg["scale"], 3)

    # Decoded fields
    record["active_alarms"] = decode_alarms(int(record["alarm_bitmap"]))
    record["state_label"]   = TURBINE_STATES.get(int(record["turbine_state"]), "Unknown")

    return record


def write_csv(record: dict):
    """Append one row to the CSV log."""
    os.makedirs("data", exist_ok=True)
    file_exists = os.path.isfile(CSV_PATH)
    with open(CSV_PATH, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_HEADERS)
        if not file_exists:
            writer.writeheader()
        # Flatten list fields for CSV
        row = {**record, "active_alarms": "|".join(record["active_alarms"])}
        writer.writerow(row)


def write_json(record: dict):
    """Overwrite latest.json with the most recent reading."""
    os.makedirs("data", exist_ok=True)
    with open(JSON_PATH, "w") as f:
        json.dump(record, f, indent=2)


def run_collector(host: str, port: int, slave_id: int, turbine_id: str, poll_sec: int):
    """Main polling loop — reconnects automatically on connection loss."""
    log.info(f"Collector starting — target: {host}:{port} slave:{slave_id} poll:{poll_sec}s")
    consecutive_errors = 0

    while True:
        client = ModbusTcpClient(host=host, port=port, timeout=3)

        if not client.connect():
            log.warning(f"Cannot connect to {host}:{port} — retrying in {poll_sec}s")
            time.sleep(poll_sec)
            continue

        log.info(f"Connected to {host}:{port}")
        consecutive_errors = 0

        try:
            while True:
                record = poll_turbine(client, slave_id, turbine_id)

                if record:
                    write_csv(record)
                    write_json(record)
                    consecutive_errors = 0

                    log.info(
                        f"[{record['turbine_id']}] "
                        f"State={record['state_label']:<10} "
                        f"Wind={record['wind_speed_ms']:.1f}m/s  "
                        f"Power={record['active_power_kw']:.0f}kW  "
                        f"GearboxTemp={record['gearbox_temp_c']:.1f}°C  "
                        f"Alarms={record['active_alarms'] or 'None'}"
                    )
                else:
                    consecutive_errors += 1
                    log.warning(f"Poll failed ({consecutive_errors} consecutive errors)")
                    if consecutive_errors >= 3:
                        log.error("Too many errors — reconnecting")
                        break

                time.sleep(poll_sec)

        except Exception as e:
            log.error(f"Unexpected error: {e}")
        finally:
            client.close()
            log.info("Connection closed")

        time.sleep(poll_sec)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Wind turbine Modbus TCP collector")
    parser.add_argument("--host",       default="127.0.0.1",  help="Modbus server host")
    parser.add_argument("--port",       default=5020, type=int, help="Modbus TCP port")
    parser.add_argument("--slave",      default=1,    type=int, help="Modbus slave ID")
    parser.add_argument("--turbine-id", default="WTG-001",     help="Turbine identifier tag")
    parser.add_argument("--poll",       default=5,    type=int, help="Poll interval in seconds")
    args = parser.parse_args()

    run_collector(
        host=args.host,
        port=args.port,
        slave_id=args.slave,
        turbine_id=args.turbine_id,
        poll_sec=args.poll,
    )
