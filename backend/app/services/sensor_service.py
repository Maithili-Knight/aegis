import math
from typing import Any, Optional

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.alert import Alert
from app.models.sensor_reading import SensorReading
from app.services.alert_service import create_or_update_alert
from app.services.asset_service import get_asset_or_404
from app.utils.datetime_utils import utc_now
from app.utils.errors import APIError
from app.utils.sensor_specs import SENSOR_SPECS, normalize_unit, parse_utc_timestamp


def _validate_numeric_value(raw_value: Any, sensor_type: str) -> float:
    """Reject booleans, non-numeric values, NaN/Inf, and out-of-range physical readings."""
    if isinstance(raw_value, bool) or not isinstance(raw_value, (int, float)):
        raise APIError(
            message=f"Sensor '{sensor_type}' value must be a finite number.",
            status_code=400,
            error_code="INVALID_SENSOR_VALUE",
        )
    numeric = float(raw_value)
    if not math.isfinite(numeric):
        raise APIError(
            message=f"Sensor '{sensor_type}' value must be finite (NaN/Inf rejected).",
            status_code=400,
            error_code="INVALID_SENSOR_VALUE",
        )

    spec = SENSOR_SPECS[sensor_type]
    if numeric < spec["min"] or numeric > spec["max"]:
        raise APIError(
            message=(
                f"Sensor '{sensor_type}' value {numeric} is outside physical limits "
                f"[{spec['min']}, {spec['max']}] {spec['unit']}."
            ),
            status_code=400,
            error_code="PHYSICAL_LIMIT_EXCEEDED",
        )
    return numeric


def _maybe_create_threshold_alert(reading: SensorReading) -> Optional[Alert]:
    """Generate an operational alert when a sensor reading breaches configured thresholds."""
    spec = SENSOR_SPECS[reading.sensor_type]
    alert_reason = None
    severity = "MEDIUM"

    if "warn_high" in spec and reading.value > spec["warn_high"]:
        alert_reason = (
            f"{reading.sensor_type} reading {reading.value:.2f} {reading.unit} "
            f"exceeded upper threshold ({spec['warn_high']} {reading.unit})."
        )
        severity = "HIGH" if reading.value <= spec["warn_high"] * 1.15 else "CRITICAL"
    elif "warn_low" in spec and reading.value < spec["warn_low"]:
        alert_reason = (
            f"{reading.sensor_type} reading {reading.value:.2f} {reading.unit} "
            f"dropped below lower threshold ({spec['warn_low']} {reading.unit})."
        )
        severity = "HIGH"

    if alert_reason is None:
        return None

    alert, created_new = create_or_update_alert(
        asset_id=reading.asset_id,
        alert_type=f"THRESHOLD_{reading.sensor_type}",
        severity=severity,
        description=alert_reason,
    )
    return alert if created_new else None


def _normalize_single_item(
    item: dict[str, Any],
    default_asset_id: Optional[int],
    default_ingestion_id: Optional[str],
    default_source: str,
) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise APIError("Each sensor reading must be a JSON object.", 400, "VALIDATION_ERROR")

    raw_asset_id = item.get("asset_id", default_asset_id)
    if isinstance(raw_asset_id, bool) or not isinstance(raw_asset_id, int):
        raise APIError("asset_id must be an integer.", 400, "VALIDATION_ERROR")

    # Ensure target asset exists (returns 404 for unknown asset_id).
    get_asset_or_404(raw_asset_id)

    sensor_type = (item.get("sensor_type") or "").strip().upper()
    if sensor_type not in SENSOR_SPECS:
        raise APIError(
            f"Unsupported sensor_type '{sensor_type}'.",
            400,
            "UNSUPPORTED_SENSOR_TYPE",
            details={"supported_sensors": sorted(SENSOR_SPECS.keys())},
        )

    spec = SENSOR_SPECS[sensor_type]
    numeric_value = _validate_numeric_value(item.get("value"), sensor_type)

    raw_unit = item.get("unit")
    unit = normalize_unit(str(raw_unit), spec["unit"]) if raw_unit is not None else spec["unit"]

    ingestion_id = (item.get("ingestion_id") or default_ingestion_id or "").strip()
    if not ingestion_id:
        raise APIError(
            "ingestion_id (or Idempotency-Key header) is required to prevent duplicate submissions.",
            400,
            "MISSING_INGESTION_ID",
        )
    if len(ingestion_id) > 128:
        raise APIError("ingestion_id must be 128 characters or fewer.", 400, "VALIDATION_ERROR")

    source = (item.get("source") or default_source or "sensor_api").strip()
    if len(source) > 64:
        raise APIError("source must be 64 characters or fewer.", 400, "VALIDATION_ERROR")
    timestamp = parse_utc_timestamp(item.get("timestamp"), fallback=utc_now())

    return {
        "asset_id": raw_asset_id,
        "sensor_type": sensor_type,
        "value": numeric_value,
        "unit": unit,
        "timestamp": timestamp,
        "source": source,
        "ingestion_id": ingestion_id,
    }


def ingest_sensor_data(
    payload: dict[str, Any],
    idempotency_header: Optional[str] = None,
) -> dict[str, Any]:
    """Validate and persist single or batch sensor readings with idempotency protection."""
    if not isinstance(payload, dict):
        raise APIError("Request body must be a JSON object.", 400, "VALIDATION_ERROR")

    default_asset_id = payload.get("asset_id")
    default_ingestion_id = payload.get("ingestion_id") or idempotency_header
    default_source = payload.get("source") or "sensor_api"

    if "readings" in payload:
        raw_items = payload["readings"]
        if not isinstance(raw_items, list) or not raw_items:
            raise APIError("readings must be a non-empty list.", 400, "VALIDATION_ERROR")
    else:
        raw_items = [payload]

    normalized_items = [
        _normalize_single_item(item, default_asset_id, default_ingestion_id, default_source)
        for item in raw_items
    ]

    # Guard against duplicates inside the same batch payload as well as persisted rows.
    seen_keys: set[tuple[int, str, str]] = set()
    created_readings: list[SensorReading] = []
    created_alerts: list[Alert] = []

    for item in normalized_items:
        key = (item["asset_id"], item["sensor_type"], item["ingestion_id"])
        if key in seen_keys:
            db.session.rollback()
            raise APIError(
                f"Duplicate sensor reading in batch for ingestion_id '{item['ingestion_id']}' "
                f"and sensor '{item['sensor_type']}'.",
                409,
                "DUPLICATE_SUBMISSION",
            )
        seen_keys.add(key)

        existing = SensorReading.query.filter_by(
            asset_id=item["asset_id"],
            sensor_type=item["sensor_type"],
            ingestion_id=item["ingestion_id"],
        ).first()
        if existing is not None:
            db.session.rollback()
            raise APIError(
                f"Duplicate sensor submission detected for ingestion_id '{item['ingestion_id']}' "
                f"and sensor '{item['sensor_type']}'.",
                409,
                "DUPLICATE_SUBMISSION",
            )

        reading = SensorReading(**item)
        db.session.add(reading)
        created_readings.append(reading)

        alert = _maybe_create_threshold_alert(reading)
        if alert is not None:
            created_alerts.append(alert)

    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise APIError(
            "Duplicate sensor submission detected by idempotency constraint.",
            409,
            "DUPLICATE_SUBMISSION",
        ) from exc

    return {
        "ingested_count": len(created_readings),
        "alerts_triggered": len(created_alerts),
        "readings": [r.to_dict() for r in created_readings],
    }


def get_asset_readings(
    asset_id: int,
    sensor_type: Optional[str] = None,
    limit: int = 100,
) -> list[SensorReading]:
    """Fetch historical sensor readings for an existing asset."""
    get_asset_or_404(asset_id)

    bounded_limit = max(1, min(limit, 1000))
    query = SensorReading.query.filter_by(asset_id=asset_id)

    if sensor_type:
        cleaned_type = sensor_type.strip().upper()
        if cleaned_type not in SENSOR_SPECS:
            raise APIError(
                f"Unsupported sensor_type '{cleaned_type}'.",
                400,
                "UNSUPPORTED_SENSOR_TYPE",
            )
        query = query.filter_by(sensor_type=cleaned_type)

    return (
        query.order_by(SensorReading.timestamp.desc(), SensorReading.id.desc())
        .limit(bounded_limit)
        .all()
    )


def get_latest_asset_readings(asset_id: int) -> list[SensorReading]:
    """Fetch the most recent reading per sensor_type ordered by UTC timestamp."""
    get_asset_or_404(asset_id)

    ranked_subq = (
        db.session.query(
            SensorReading.id.label("reading_id"),
            func.row_number()
            .over(
                partition_by=SensorReading.sensor_type,
                order_by=(SensorReading.timestamp.desc(), SensorReading.id.desc()),
            )
            .label("rn"),
        )
        .filter(SensorReading.asset_id == asset_id)
        .subquery()
    )

    return (
        db.session.query(SensorReading)
        .join(ranked_subq, SensorReading.id == ranked_subq.c.reading_id)
        .filter(ranked_subq.c.rn == 1)
        .order_by(SensorReading.sensor_type.asc())
        .all()
    )
