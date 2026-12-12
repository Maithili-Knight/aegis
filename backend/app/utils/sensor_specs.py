from datetime import datetime, timezone
from typing import Any, Optional

from app.utils.errors import APIError

# Physical bounds grounded in UCI Hydraulic Systems dataset & industrial pump physics.
SENSOR_SPECS: dict[str, dict[str, Any]] = {
    "PS1": {"unit": "bar", "min": 0.0, "max": 400.0, "warn_high": 185.0},
    "PS2": {"unit": "bar", "min": 0.0, "max": 400.0, "warn_high": 165.0},
    "PS3": {"unit": "bar", "min": 0.0, "max": 100.0, "warn_high": 15.0},
    "PS4": {"unit": "bar", "min": 0.0, "max": 100.0, "warn_high": 15.0},
    "PS5": {"unit": "bar", "min": 0.0, "max": 100.0, "warn_high": 15.0},
    "PS6": {"unit": "bar", "min": 0.0, "max": 100.0, "warn_high": 15.0},
    "EPS1": {"unit": "W", "min": 0.0, "max": 50000.0, "warn_high": 2800.0},
    "FS1": {"unit": "l/min", "min": 0.0, "max": 500.0, "warn_low": 2.0},
    "FS2": {"unit": "l/min", "min": 0.0, "max": 500.0, "warn_low": 7.5},
    "TS1": {"unit": "C", "min": -20.0, "max": 200.0, "warn_high": 55.0},
    "TS2": {"unit": "C", "min": -20.0, "max": 200.0, "warn_high": 60.0},
    "TS3": {"unit": "C", "min": -20.0, "max": 200.0, "warn_high": 57.0},
    "TS4": {"unit": "C", "min": -20.0, "max": 200.0, "warn_high": 52.0},
    "VS1": {"unit": "mm/s", "min": 0.0, "max": 100.0, "warn_high": 1.2},
    "CE": {"unit": "%", "min": 0.0, "max": 100.0, "warn_low": 20.0},
    "CP": {"unit": "kW", "min": 0.0, "max": 100.0, "warn_high": 3.0},
    "SE": {"unit": "%", "min": 0.0, "max": 105.0, "warn_low": 35.0},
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
