"""
turbine_simulator.py
--------------------
Simulates a wind turbine RTU as a Modbus TCP server.
Compatible with pymodbus 3.x (uses asyncio server API).

Holding registers (FC03) mirror real-world turbine telemetry:

  Register  Tag                 Scale   Unit
  --------  ------------------  ------  ------
  0         Wind speed          x0.1    m/s
  1         Rotor RPM           x0.1    RPM
  2         Active power        x0.1    kW
  3         Grid voltage (L-L)  x0.1    V
  4         Grid frequency      x0.01   Hz
  5         Nacelle temperature x0.1    degC
  6         Gearbox temperature x0.1    degC
  7         Alarm status        --      bitmap
  8         Turbine state       --      enum
  9         Total energy        x1      MWh

Alarm bitmap (register 7):
  Bit 0 = High vibration
  Bit 1 = Gearbox overtemp
  Bit 2 = Grid fault
  Bit 3 = Emergency stop active

Turbine state (register 8):
  0=Stopped  1=Starting  2=Running  3=Curtailed  4=Fault
"""

import asyncio
import math
import random
import logging
import threading
import time
from pymodbus.server import StartAsyncTcpServer
from pymodbus.datastore import (
    ModbusSlaveContext,
    ModbusServerContext,
    ModbusSequentialDataBlock,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [SIMULATOR] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

# --- Configuration ---
HOST        = "0.0.0.0"
PORT        = 5020
UPDATE_HZ   = 1
RATED_POWER = 2500   # kW

# --- Datastore — pre-populated with safe defaults ---
DEFAULTS = [
    85,     # wind speed   8.5 m/s
    85,     # rotor RPM    8.5 RPM
    500,    # power        50.0 kW
    37500,  # voltage      3750.0 V
    6000,   # frequency    60.00 Hz
    220,    # nacelle temp 22.0 °C
    450,    # gearbox temp 45.0 °C
    0,      # alarms       none
    2,      # state        Running
    0,      # energy MWh   0
]
store   = ModbusSlaveContext(hr=ModbusSequentialDataBlock(0, DEFAULTS))
context = ModbusServerContext(slaves=store, single=True)


def simulate_wind_speed(t: float) -> float:
    base       = 8.5
    diurnal    = 2.5 * math.sin(t / 3600 * math.pi)
    turbulence = random.gauss(0, 0.4)
    return max(0.0, min(25.0, base + diurnal + turbulence))


def wind_to_power(wind_ms: float) -> float:
    cut_in, rated, cut_out = 3.0, 12.0, 25.0
    if wind_ms < cut_in or wind_ms >= cut_out:
        return 0.0
    if wind_ms >= rated:
        return float(RATED_POWER)
    return RATED_POWER * ((wind_ms - cut_in) / (rated - cut_in)) ** 3


async def update_registers():
    """Async task — updates holding registers every second."""
    t            = 0.0
    total_energy = 0.0
    log.info("Register update task started")

    while True:
        wind_ms   = simulate_wind_speed(t)
        power_kw  = wind_to_power(wind_ms)
        rotor_rpm = max(0.0, (wind_ms / 12.0) * 16.0)

        total_energy   += (power_kw * UPDATE_HZ) / 3_600_000
        gearbox_temp    = 45.0 + (power_kw / RATED_POWER) * 30.0 + random.gauss(0, 0.5)
        nacelle_temp    = 22.0 + (power_kw / RATED_POWER) * 8.0  + random.gauss(0, 0.3)
        grid_voltage    = 3750.0 + random.gauss(0, 5.0)
        grid_frequency  = 60.0   + random.gauss(0, 0.02)

        if power_kw > 0:
            state = 2
        elif wind_ms < 3.0:
            state = 0
        else:
            state = 1

        alarms = 0
        if gearbox_temp > 72.0:
            alarms |= (1 << 1)

        regs = [
            int(max(0, min(65535, wind_ms        * 10))),
            int(max(0, min(65535, rotor_rpm      * 10))),
            int(max(0, min(65535, power_kw       * 10))),
            int(max(0, min(65535, grid_voltage   * 10))),
            int(max(0, min(65535, grid_frequency * 100))),
            int(max(0, min(65535, nacelle_temp   * 10))),
            int(max(0, min(65535, gearbox_temp   * 10))),
            alarms,
            state,
            int(max(0, min(65535, total_energy))),
        ]

        store.setValues(3, 0, regs)

        log.info(
            f"Wind={wind_ms:.1f}m/s  Power={power_kw:.0f}kW  "
            f"GearboxTemp={gearbox_temp:.1f}°C  State={state}  Alarms={alarms:04b}"
        )
        t += UPDATE_HZ
        await asyncio.sleep(UPDATE_HZ)


async def main():
    log.info(f"Starting wind turbine Modbus TCP simulator on {HOST}:{PORT}")

    # Start register update task alongside the server
    asyncio.create_task(update_registers())

    await StartAsyncTcpServer(
        context=context,
        address=(HOST, PORT),
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Simulator stopped")
