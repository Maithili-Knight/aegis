from datetime import datetime, timezone
from typing import Any, Optional

from app.utils.errors import APIError

# Initial demonstration threshold configuration grounded exclusively in observed
# min/max ranges across the 2,205 cycles of UCI Hydraulic Systems Dataset (ID 447)
# documented in ml/dataset_report.md. Administrators can override or deactivate these.
UCI_DATASET_DEMO_THRESHOLDS: dict[str, dict[str, Any]] = {
    "PS1": {
        "unit": "bar",
        "min": 133.13,
        "max": 191.92,
        "warn": 185.0,
        "crit": 190.0,
        "comparison_mode": "ABOVE",
    },
    "PS2": {
        "unit": "bar",
        "min": 0.0,
        "max": 167.77,
        "warn": 160.0,
        "crit": 165.0,
        "comparison_mode": "ABOVE",
    },
    "PS3": {
        "unit": "bar",
        "min": 0.0,
        "max": 18.828,
        "warn": 12.0,
        "crit": 15.0,
        "comparison_mode": "ABOVE",
    },
    "PS4": {
        "unit": "bar",
        "min": 0.0,
        "max": 10.266,
        "warn": 8.5,
        "crit": 9.8,
        "comparison_mode": "ABOVE",
    },
    "PS5": {
        "unit": "bar",
        "min": 8.318,
        "max": 10.041,
        "warn": 9.7,
        "crit": 9.95,
        "comparison_mode": "ABOVE",
    },
    "PS6": {
        "unit": "bar",
        "min": 8.268,
        "max": 9.910,
        "warn": 9.6,
        "crit": 9.8,
        "comparison_mode": "ABOVE",
    },
    "EPS1": {
        "unit": "W",
        "min": 2097.8,
        "max": 2995.2,
        "warn": 2800.0,
        "crit": 2920.0,
        "comparison_mode": "ABOVE",
    },
    "FS1": {
        "unit": "l/min",
        "min": 0.0,
        "max": 20.479,
        "warn": 2.0,
        "crit": 1.0,
        "comparison_mode": "BELOW",
    },
    "FS2": {
        "unit": "l/min",
        "min": 8.764,
        "max": 10.453,
        "warn": 9.1,
        "crit": 8.85,
        "comparison_mode": "BELOW",
    },
    "TS1": {
        "unit": "C",
        "min": 34.984,
        "max": 58.207,
        "warn": 55.0,
        "crit": 57.5,
        "comparison_mode": "ABOVE",
    },
    "TS2": {
        "unit": "C",
        "min": 40.707,
        "max": 62.176,
        "warn": 58.0,
        "crit": 61.0,
        "comparison_mode": "ABOVE",
    },
    "TS3": {
        "unit": "C",
        "min": 38.145,
        "max": 59.539,
        "warn": 56.0,
        "crit": 58.5,
        "comparison_mode": "ABOVE",
    },
    "TS4": {
        "unit": "C",
        "min": 30.355,
        "max": 53.145,
        "warn": 50.0,
        "crit": 52.0,
        "comparison_mode": "ABOVE",
    },
    "VS1": {
        "unit": "mm/s",
        "min": 0.483,
        "max": 2.546,
        "warn": 1.2,
        "crit": 1.8,
        "comparison_mode": "ABOVE",
    },
    "CE": {
        "unit": "%",
        "min": 17.042,
        "max": 48.777,
        "warn": 20.0,
        "crit": 18.0,
        "comparison_mode": "BELOW",
    },
    "CP": {
        "unit": "kW",
        "min": 1.016,
        "max": 2.909,
        "warn": 2.5,
        "crit": 2.8,
        "comparison_mode": "ABOVE",
    },
    "SE": {
        "unit": "%",
        "min": 0.0,
        "max": 100.6,
        "warn": 35.0,
        "crit": 20.0,
        "comparison_mode": "BELOW",
    },
}

# Backward-compatible catalog view referencing the UCI demo defaults.
SENSOR_SPECS: dict[str, dict[str, Any]] = {
    sensor_type: {
        "unit": spec["unit"],
        "min": spec["min"],
        "max": spec["max"],
        "comparison_mode": spec["comparison_mode"],
        **({"warn_high": spec["warn"]} if spec["comparison_mode"] == "ABOVE" else {"warn_low": spec["warn"]}),
    }
    for sensor_type, spec in UCI_DATASET_DEMO_THRESHOLDS.items()
}

UNIT_ALIASES = {
    "°c": "C",
    "degc": "C",
    "c": "C",
}


def normalize_unit(unit: str, canonical: str) -> str:
    cleaned = unit.strip()
    if cleaned == canonical:
        return canonical
    if UNIT_ALIASES.get(cleaned.lower()) == canonical:
        return canonical
    raise APIError(
        message=f"Invalid unit '{unit}' for sensor expecting '{canonical}'.",
        status_code=400,
        error_code="VALIDATION_ERROR",
    )


def parse_utc_timestamp(raw_value: Optional[Any], fallback: datetime) -> datetime:
    """Parse an ISO-8601 timestamp string and normalize to UTC."""
    if raw_value is None:
        return fallback
    if not isinstance(raw_value, str) or not raw_value.strip():
        raise APIError(
            message="timestamp must be a valid ISO-8601 string.",
            status_code=400,
            error_code="VALIDATION_ERROR",
        )
    text = raw_value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise APIError(
            message=f"Invalid timestamp format: '{raw_value}'. Expected ISO-8601.",
            status_code=400,
            error_code="VALIDATION_ERROR",
        ) from exc

    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)
