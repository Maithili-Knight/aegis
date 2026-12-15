import math
from typing import Any, Optional

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.alert import Alert
from app.models.sensor_reading import SensorReading
from app.models.sensor_threshold import SensorThreshold
from app.services.alert_service import create_or_update_alert
from app.services.asset_service import get_asset_or_404
from app.services.realtime_service import emit_realtime_event
from app.services.threshold_service import evaluate_sensor_reading_against_threshold
from app.utils.datetime_utils import utc_now
from app.utils.errors import APIError
from app.utils.sensor_specs import SENSOR_SPECS, parse_utc_timestamp


def _validate_finite_numeric(raw_value: Any, sensor_type: str) -> float:
    """Reject booleans, non-numeric values, and NaN/Inf values."""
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
    return numeric


def _is_known_or_configured_sensor(asset_id: int, asset_type: str, sensor_type: str) -> bool:
    if sensor_type in SENSOR_SPECS:
        return True
    has_asset_rule = (
        SensorThreshold.query.filter_by(asset_id=asset_id, sensor_type=sensor_type).first()
        is not None
    )
    if has_asset_rule:
        return True
    normalized_type = (asset_type or "").strip().upper()
    return (
        SensorThreshold.query.filter_by(
            asset_id=None, asset_type=normalized_type, sensor_type=sensor_type
        ).first()
        is not None
    )


def _normalize_single_item(
    item: dict[str, Any],
    default_asset_id: Optional[int],
    default_ingestion_id: Optional[str],
    default_source: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if not isinstance(item, dict):
        raise APIError("Each sensor reading must be a JSON object.", 400, "VALIDATION_ERROR")

    raw_asset_id = item.get("asset_id", default_asset_id)
    if isinstance(raw_asset_id, bool) or not isinstance(raw_asset_id, int):
        raise APIError("asset_id must be an integer.", 400, "VALIDATION_ERROR")

    asset = get_asset_or_404(raw_asset_id)

    sensor_type = (item.get("sensor_type") or "").strip().upper()
    if not sensor_type or not _is_known_or_configured_sensor(
        asset.id, asset.asset_type, sensor_type
    ):
        raise APIError(
            f"Unsupported sensor_type '{sensor_type}'.",
            400,
            "UNSUPPORTED_SENSOR_TYPE",
            details={"supported_sensors": sorted(SENSOR_SPECS.keys())},
        )

    numeric_value = _validate_finite_numeric(item.get("value"), sensor_type)
    evaluation = evaluate_sensor_reading_against_threshold(
        asset=asset,
        sensor_type=sensor_type,
        numeric_value=numeric_value,
        raw_unit=item.get("unit"),
    )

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

    reading_data = {
        "asset_id": raw_asset_id,
        "sensor_type": sensor_type,
        "value": numeric_value,
        "unit": evaluation["unit"],
        "timestamp": timestamp,
        "source": source,
        "ingestion_id": ingestion_id,
    }
    return reading_data, evaluation


def ingest_sensor_data(
    payload: dict[str, Any],
    idempotency_header: Optional[str] = None,
) -> dict[str, Any]:
    """Validate and persist single or batch sensor readings with configured threshold checks."""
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

    normalized_pairs = [
        _normalize_single_item(item, default_asset_id, default_ingestion_id, default_source)
        for item in raw_items
    ]

    # Guard against duplicates inside the same batch payload as well as persisted rows.
    seen_keys: set[tuple[int, str, str]] = set()
    created_readings: list[SensorReading] = []
    created_alerts: list[Alert] = []
    alert_events: list[tuple[Alert, bool]] = []
    evaluations: list[dict[str, Any]] = []
    unconfigured_sensors: set[str] = set()
    unconfigured_count = 0

    for reading_data, evaluation in normalized_pairs:
        key = (
            reading_data["asset_id"],
            reading_data["sensor_type"],
            reading_data["ingestion_id"],
        )
        if key in seen_keys:
            db.session.rollback()
            raise APIError(
                f"Duplicate sensor reading in batch for ingestion_id '{reading_data['ingestion_id']}' "
                f"and sensor '{reading_data['sensor_type']}'.",
                409,
                "DUPLICATE_SUBMISSION",
            )
        seen_keys.add(key)

        existing = SensorReading.query.filter_by(
            asset_id=reading_data["asset_id"],
            sensor_type=reading_data["sensor_type"],
            ingestion_id=reading_data["ingestion_id"],
        ).first()
        if existing is not None:
            db.session.rollback()
            raise APIError(
                f"Duplicate sensor submission detected for ingestion_id '{reading_data['ingestion_id']}' "
                f"and sensor '{reading_data['sensor_type']}'.",
                409,
                "DUPLICATE_SUBMISSION",
            )

        reading = SensorReading(**reading_data)
        db.session.add(reading)
        created_readings.append(reading)

        if not evaluation["configured"]:
            unconfigured_count += 1
            unconfigured_sensors.add(reading_data["sensor_type"])

        evaluations.append(
            {
                "asset_id": reading_data["asset_id"],
                "sensor_type": reading_data["sensor_type"],
                "status": evaluation["status"],
                "configured": evaluation["configured"],
                "threshold_id": evaluation["threshold_id"],
                "threshold_source": evaluation["threshold_source"],
                "configuration_reason": evaluation["configuration_reason"],
                "is_demo_default": evaluation["is_demo_default"],
            }
        )

        if evaluation["alert_type"] is not None:
            alert, created_new = create_or_update_alert(
                asset_id=reading.asset_id,
                alert_type=evaluation["alert_type"],
                severity=evaluation["alert_severity"],
                description=evaluation["alert_description"],
            )
            if created_new:
                created_alerts.append(alert)
            alert_events.append((alert, created_new))

    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise APIError(
            "Duplicate sensor submission detected by idempotency constraint.",
            409,
            "DUPLICATE_SUBMISSION",
        ) from exc

    readings_by_asset: dict[int, list[SensorReading]] = {}
    for r in created_readings:
        readings_by_asset.setdefault(r.asset_id, []).append(r)
    for asset_id_key, batch in readings_by_asset.items():
        latest_r = max(batch, key=lambda item: item.timestamp)
        emit_realtime_event(
            "sensor.ingested",
            {
                "asset_id": asset_id_key,
                "asset_code": latest_r.asset.asset_code if latest_r.asset else None,
                "ingested_count": len(batch),
                "sensor_types": sorted({item.sensor_type for item in batch}),
                "contains_simulated": any(item.is_simulated for item in batch),
                "latest_timestamp": latest_r.to_dict()["timestamp"],
            },
        )
    for alert_obj, is_new in alert_events:
        emit_realtime_event(
            "alert.created" if is_new else "alert.updated",
            {
                "alert_id": alert_obj.id,
                "asset_id": alert_obj.asset_id,
                "alert_type": alert_obj.alert_type,
                "severity": alert_obj.severity,
                "status": alert_obj.status,
            },
        )

    return {
        "ingested_count": len(created_readings),
        "alerts_triggered": len(created_alerts),
        "unconfigured_count": unconfigured_count,
        "unconfigured_sensors": sorted(unconfigured_sensors),
        "threshold_evaluations": evaluations,
        "readings": [r.to_dict() for r in created_readings],
    }


def get_asset_readings(
    asset_id: int,
    sensor_type: Optional[str] = None,
    limit: int = 100,
) -> list[SensorReading]:
    """Fetch historical sensor readings for an existing asset."""
    asset = get_asset_or_404(asset_id)

    bounded_limit = max(1, min(limit, 1000))
    query = SensorReading.query.filter_by(asset_id=asset_id)

    if sensor_type:
        cleaned_type = sensor_type.strip().upper()
        if not _is_known_or_configured_sensor(asset.id, asset.asset_type, cleaned_type):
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
