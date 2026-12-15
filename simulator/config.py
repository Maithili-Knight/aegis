"""Configuration and sensor baseline profiles for the AEGIS industrial sensor simulator.

Distinction of sources:
- Baseline means and standard deviations for healthy operation (`NORMAL`) are grounded
  in Task 1 exploratory statistics computed from UCI Hydraulic Systems Dataset (ID 447)
  `internal_pump_leakage == 0` cycles.
- Per-asset offsets, degradation slopes, sudden anomaly multipliers, missing-channel masks,
  and delayed-timestamp offsets are synthetic simulation assumptions.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Literal

OperatingMode = Literal[
    "NORMAL",
    "DEGRADING",
    "ANOMALOUS",
    "MISSING_DATA",
    "DELAYED_DATA",
]

VALID_MODES: tuple[OperatingMode, ...] = (
    "NORMAL",
    "DEGRADING",
    "ANOMALOUS",
    "MISSING_DATA",
    "DELAYED_DATA",
)


@dataclass(frozen=True)
class SensorBaseline:
    """Normal operating range and degradation/anomaly parameters for a sensor."""

    sensor_type: str
    unit: str
    normal_mean: float
    normal_std: float
    physical_min: float
    physical_max: float
    # Synthetic degradation shift applied at 100% degradation severity
    degradation_delta: float
    # Synthetic sudden anomaly value / shift for abnormal fault injection
    anomaly_value: float


# Sensor baselines grounded in UCI Dataset 447 (`internal_pump_leakage == 0` cycle means)
# paired with verified UCI Dataset 447 min/max bounds for initial HYDRAULIC_PUMP demo thresholds.
UCI_PUMP_SENSOR_BASELINES: dict[str, SensorBaseline] = {
    "PS1": SensorBaseline("PS1", "bar", 159.09, 2.44, 133.13, 191.92, +6.5, 190.8),
    "PS2": SensorBaseline("PS2", "bar", 107.92, 2.36, 0.0, 167.77, +5.0, 166.5),
    "PS3": SensorBaseline("PS3", "bar", 1.84, 0.14, 0.0, 18.828, -0.35, 16.0),
    "PS5": SensorBaseline("PS5", "bar", 9.16, 0.58, 8.318, 10.041, +0.25, 9.98),
    "EPS1": SensorBaseline("EPS1", "W", 2467.50, 62.95, 2097.8, 2995.2, +160.0, 2940.0),
    "FS1": SensorBaseline("FS1", "l/min", 6.60, 0.38, 0.0, 20.479, -1.45, 0.85),
    "FS2": SensorBaseline("FS2", "l/min", 9.65, 0.45, 8.764, 10.453, -0.40, 8.80),
    "TS1": SensorBaseline("TS1", "C", 45.24, 2.20, 34.984, 58.207, +8.5, 57.8),
    "TS2": SensorBaseline("TS2", "C", 50.37, 2.10, 40.707, 62.176, +7.5, 61.5),
    "VS1": SensorBaseline("VS1", "mm/s", 0.605, 0.048, 0.483, 2.546, +0.28, 1.95),
    "CE": SensorBaseline("CE", "%", 31.32, 3.50, 17.042, 48.777, -8.0, 17.5),
    "CP": SensorBaseline("CP", "kW", 1.81, 0.28, 1.016, 2.909, +0.40, 2.82),
    "SE": SensorBaseline("SE", "%", 59.16, 3.31, 0.0, 100.6, -16.0, 18.5),
}


@dataclass
class SimulatorConfig:
    """Runtime configuration for the AEGIS telemetry simulator."""

    api_base_url: str = field(
        default_factory=lambda: os.getenv("AEGIS_API_BASE_URL", "http://localhost:5000/api")
    )
    email: str = field(default_factory=lambda: os.getenv("AEGIS_SIM_EMAIL", ""))
    password: str = field(default_factory=lambda: os.getenv("AEGIS_SIM_PASSWORD", ""))
    seed: int = 42
    interval_seconds: float = 2.0
    cycles: int = 10
    missing_drop_fraction: float = 0.35
    delay_minutes_min: int = 15
    delay_minutes_max: int = 45
    request_timeout_seconds: float = 10.0
    verify_edge_cases: bool = False
    asset_modes: dict[int, OperatingMode] = field(default_factory=dict)

    def validate(self) -> None:
        if not self.email or not self.password:
            raise ValueError(
                "Simulator credentials are required. Set AEGIS_SIM_EMAIL and "
                "AEGIS_SIM_PASSWORD environment variables or pass --email and --password."
            )
        if self.interval_seconds < 0:
            raise ValueError("interval_seconds must be >= 0.")
        if self.cycles < 1:
            raise ValueError("cycles must be >= 1.")
        if not (0.0 < self.missing_drop_fraction < 1.0):
            raise ValueError("missing_drop_fraction must be between 0 and 1.")
        for asset_id, mode in self.asset_modes.items():
            if mode not in VALID_MODES:
                raise ValueError(
                    f"Invalid mode '{mode}' for asset {asset_id}. Must be one of {VALID_MODES}."
                )
