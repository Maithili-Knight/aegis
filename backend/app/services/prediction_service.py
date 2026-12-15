"""ML prediction, SHAP explainability, and Isolation Forest orchestration service."""

from __future__ import annotations

import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import numpy as np
from flask import current_app

from app.extensions import db
from app.models.prediction import Prediction
from app.models.sensor_reading import SensorReading
from app.services.alert_service import create_or_update_alert
from app.services.asset_service import get_asset_or_404
from app.services.realtime_service import emit_realtime_event
from app.utils.datetime_utils import utc_now
from app.utils.errors import APIError
from app.utils.sensor_specs import SENSOR_SPECS, parse_utc_timestamp

CONDITION_CODES = {
    0: "NO_LEAKAGE",
    1: "WEAK_LEAKAGE",
    2: "SEVERE_LEAKAGE",
}


def _ensure_ml_package_importable() -> None:
    repo_root = str(Path(__file__).resolve().parents[3])
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _compute_derived_health_score(
    probabilities: dict[str, float],
    is_anomaly: bool,
    anomaly_score: float,
    validation_passed: bool,
) -> float:
    """Compute a 0-100 heuristic asset health index (not a calibrated failure probability)."""
    p1 = float(probabilities.get("1", 0.0))
    p2 = float(probabilities.get("2", 0.0))
    severity_index = min(1.0, max(0.0, 0.5 * p1 + 1.0 * p2))
    anomaly_penalty = 0.15 * float(anomaly_score) if (validation_passed and is_anomaly) else 0.0
    score = 100.0 * (1.0 - severity_index) * (1.0 - anomaly_penalty)
    return round(max(0.0, min(100.0, score)), 2)


def _aggregate_db_readings_to_cycle_features(
    asset_id: int,
    window_size: int,
    min_readings: int,
    min_distinct_sensors: int,
    max_staleness_seconds: int,
    allow_stale: bool,
) -> tuple[dict[str, Any], datetime, str, int, bool]:
    """Aggregate recent SensorReading rows from PostgreSQL/SQLAlchemy into 119 cycle stats."""
    readings = (
        SensorReading.query.filter_by(asset_id=asset_id)
        .order_by(SensorReading.timestamp.desc(), SensorReading.id.desc())
        .limit(window_size)
        .all()
    )

    if not readings:
        raise APIError(
            f"Insufficient sensor data: asset {asset_id} has no recorded sensor readings.",
            422,
            "INSUFFICIENT_DATA",
        )

    grouped: dict[str, list[float]] = {}
    latest_ts = _as_utc(readings[0].timestamp)
    contains_simulated = False
    for row in readings:
        grouped.setdefault(row.sensor_type, []).append(float(row.value))
        if row.is_simulated:
            contains_simulated = True
        ts = _as_utc(row.timestamp)
        if ts > latest_ts:
            latest_ts = ts

    if len(readings) < min_readings or len(grouped) < min_distinct_sensors:
        raise APIError(
            (
                f"Insufficient sensor history for asset {asset_id}: found {len(readings)} "
                f"reading(s) across {len(grouped)} channel(s); require at least {min_readings} "
                f"readings across {min_distinct_sensors} distinct channels."
            ),
            422,
            "INSUFFICIENT_DATA",
            details={
                "readings_found": len(readings),
                "distinct_sensors": len(grouped),
                "min_readings": min_readings,
                "min_distinct_sensors": min_distinct_sensors,
            },
        )

    age_seconds = (utc_now() - latest_ts).total_seconds()
    is_stale = age_seconds > max_staleness_seconds
    if is_stale and not allow_stale:
        raise APIError(
            (
                f"Sensor telemetry for asset {asset_id} is stale "
                f"(latest reading age {age_seconds:.0f}s > {max_staleness_seconds}s threshold)."
            ),
            422,
            "STALE_SENSOR_DATA",
            details={
                "age_seconds": round(age_seconds, 1),
                "max_staleness_seconds": max_staleness_seconds,
            },
        )

    feature_dict: dict[str, Any] = {}
    for sensor_name in SENSOR_SPECS:
        vals = grouped.get(sensor_name)
        if not vals:
            for stat in ("mean", "std", "min", "max", "rms", "range", "cv"):
                feature_dict[f"{sensor_name}_{stat}"] = np.nan
            continue

        arr = np.asarray(vals, dtype=np.float64)
        mean_v = float(np.mean(arr))
        std_v = float(np.std(arr, ddof=0))
        min_v = float(np.min(arr))
        max_v = float(np.max(arr))
        rms_v = float(np.sqrt(np.mean(np.square(arr))))
        range_v = max_v - min_v
        cv_v = (std_v / abs(mean_v)) if abs(mean_v) > 1e-9 else 0.0

        feature_dict[f"{sensor_name}_mean"] = mean_v
        feature_dict[f"{sensor_name}_std"] = std_v
        feature_dict[f"{sensor_name}_min"] = min_v
        feature_dict[f"{sensor_name}_max"] = max_v
        feature_dict[f"{sensor_name}_rms"] = rms_v
        feature_dict[f"{sensor_name}_range"] = range_v
        feature_dict[f"{sensor_name}_cv"] = cv_v

    if is_stale:
        validity_status = "STALE_DATA"
    elif len(grouped) < len(SENSOR_SPECS):
        validity_status = "PARTIAL_IMPUTED"
    else:
        validity_status = "VALID"

    return feature_dict, latest_ts, validity_status, len(readings), contains_simulated


def _validate_direct_cycle_features(raw_features: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw_features, dict) or not raw_features:
        raise APIError("cycle_features must be a non-empty JSON object.", 400, "VALIDATION_ERROR")

    cleaned: dict[str, Any] = {}
    for key, val in raw_features.items():
        if val is None:
            cleaned[key] = np.nan
            continue
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise APIError(
                f"cycle_features['{key}'] must be numeric.", 400, "INVALID_SENSOR_VALUE"
            )
        num = float(val)
        if not math.isfinite(num):
            raise APIError(
                f"cycle_features['{key}'] must be finite.", 400, "INVALID_SENSOR_VALUE"
            )
        cleaned[key] = num
    return cleaned


def run_prediction_for_asset(
    asset_id: int,
    options: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Run supervised classification, SHAP explanation, and anomaly detection for an asset."""
    asset = get_asset_or_404(asset_id)
    opts = options if isinstance(options, dict) else {}

    window_size = int(opts.get("window_size", 500))
    min_readings = int(opts.get("min_readings", 3))
    min_distinct_sensors = int(opts.get("min_distinct_sensors", 2))
    max_staleness = int(
        opts.get(
            "max_staleness_seconds",
            current_app.config.get("PREDICTION_MAX_STALENESS_SECONDS", 3600),
        )
    )
    allow_stale = bool(opts.get("allow_stale", False))

    if "cycle_features" in opts and opts["cycle_features"] is not None:
        feature_dict = _validate_direct_cycle_features(opts["cycle_features"])
        reference_ts = parse_utc_timestamp(opts.get("timestamp"), fallback=utc_now())
        age_seconds = (utc_now() - reference_ts).total_seconds()
        if age_seconds > max_staleness and not allow_stale:
            raise APIError(
                f"Provided cycle_features timestamp is stale ({age_seconds:.0f}s > {max_staleness}s).",
                422,
                "STALE_SENSOR_DATA",
            )
        data_validity_status = "STALE_DATA" if age_seconds > max_staleness else "VALID"
        history_count = 1
        contains_simulated = False
    else:
        feature_dict, reference_ts, data_validity_status, history_count, contains_simulated = (
            _aggregate_db_readings_to_cycle_features(
                asset_id=asset.id,
                window_size=max(10, min(window_size, 5000)),
                min_readings=max(1, min_readings),
                min_distinct_sensors=max(1, min_distinct_sensors),
                max_staleness_seconds=max_staleness,
                allow_stale=allow_stale,
            )
        )

    models_dir = Path(current_app.config["ML_MODELS_DIR"])
    from app.services.ml_governance_service import get_active_model_version_name

    model_version = get_active_model_version_name() or current_app.config.get("ML_MODEL_VERSION")

    try:
        _ensure_ml_package_importable()
        from ml.anomaly import detect_anomaly
        from ml.explain import explain_prediction

        shap_result = explain_prediction(
            input_features=feature_dict,
            top_k=8,
            models_dir=models_dir,
            model_version=model_version,
        )
        anomaly_result = detect_anomaly(
            sensor_features=feature_dict,
            timestamp=reference_ts,
            reference_time=utc_now(),
            max_staleness_seconds=float(max_staleness),
            history_count=history_count,
            min_history_cycles=1,
            models_dir=models_dir,
            model_version=shap_result["model_version"],
        )
    except APIError:
        raise
    except Exception as exc:
        current_app.logger.exception("ML model execution failed: %s", exc)
        raise APIError(
            "Prediction model artifacts could not be loaded or executed.",
            status_code=503,
            error_code="MODEL_UNAVAILABLE",
            details=str(exc),
        ) from exc

    if not anomaly_result["validation_passed"]:
        if anomaly_result["anomaly_type"] == "INVALID_PHYSICAL_RANGE":
            raise APIError(
                anomaly_result["explanation"],
                status_code=400,
                error_code="PHYSICAL_LIMIT_EXCEEDED",
            )
        if data_validity_status == "VALID":
            data_validity_status = anomaly_result["anomaly_type"]

    predicted_class = int(shap_result["predicted_class"])
    predicted_condition = CONDITION_CODES.get(predicted_class, "UNKNOWN")
    probabilities = shap_result["probabilities"]

    health_score = _compute_derived_health_score(
        probabilities=probabilities,
        is_anomaly=bool(anomaly_result["is_anomaly"]),
        anomaly_score=float(anomaly_result["anomaly_score"]),
        validation_passed=bool(anomaly_result["validation_passed"]),
    )

    prediction = Prediction(
        asset_id=asset.id,
        predicted_class=predicted_class,
        predicted_condition=predicted_condition,
        class_probabilities=probabilities,
        health_score=health_score,
        model_version=shap_result["model_version"],
        top_features=shap_result["top_features"],
        explanation=shap_result["explanation"],
        is_anomaly=bool(anomaly_result["is_anomaly"]),
        anomaly_score=float(anomaly_result["anomaly_score"]),
        anomaly_type=str(anomaly_result["anomaly_type"]),
        data_validity_status=data_validity_status,
    )
    db.session.add(prediction)

    # Alert generation with duplicate prevention & conservative severe escalation
    alerts_created_or_updated: list[dict[str, Any]] = []
    alert_emit_queue: list[tuple[Any, bool]] = []
    p_severe = float(probabilities.get("2", 0.0))

    if predicted_class == 2:
        alert, created_new = create_or_update_alert(
            asset_id=asset.id,
            alert_type="ML_SEVERE_PUMP_LEAKAGE",
            severity="CRITICAL",
            description=(
                f"ML model ({shap_result['model_version']}) predicted SEVERE_LEAKAGE "
                f"(score={p_severe:.2f}). {shap_result['explanation']}"
            ),
        )
        alerts_created_or_updated.append({"alert_type": alert.alert_type, "created_new": created_new})
        alert_emit_queue.append((alert, created_new))
    elif predicted_class == 1 or p_severe >= 0.30:
        sev = "HIGH" if p_severe >= 0.30 else "MEDIUM"
        alert, created_new = create_or_update_alert(
            asset_id=asset.id,
            alert_type="ML_PUMP_DEGRADATION",
            severity=sev,
            description=(
                f"ML model ({shap_result['model_version']}) predicted {predicted_condition}. "
                f"{shap_result['explanation']}"
            ),
        )
        alerts_created_or_updated.append({"alert_type": alert.alert_type, "created_new": created_new})
        alert_emit_queue.append((alert, created_new))

    if anomaly_result["validation_passed"] and anomaly_result["is_anomaly"]:
        alert, created_new = create_or_update_alert(
            asset_id=asset.id,
            alert_type="ML_SENSOR_ANOMALY",
            severity="MEDIUM",
            description=anomaly_result["explanation"],
        )
        alerts_created_or_updated.append({"alert_type": alert.alert_type, "created_new": created_new})
        alert_emit_queue.append((alert, created_new))

    # Keep active asset status synchronized unless asset is under maintenance/decommissioned
    if asset.status in ("OPERATIONAL", "WARNING", "CRITICAL"):
        if predicted_class == 2:
            asset.status = "CRITICAL"
        elif predicted_class == 1 or (anomaly_result["validation_passed"] and anomaly_result["is_anomaly"]):
            asset.status = "WARNING"
        else:
            asset.status = "OPERATIONAL"

    db.session.commit()

    emit_realtime_event(
        "prediction.generated",
        {
            "prediction_id": prediction.id,
            "asset_id": asset.id,
            "asset_code": asset.asset_code,
            "predicted_class": predicted_class,
            "predicted_condition": predicted_condition,
            "health_score": float(health_score),
            "is_anomaly": bool(anomaly_result["is_anomaly"]),
            "model_version": shap_result["model_version"],
        },
    )
    for alert_obj, is_new in alert_emit_queue:
        emit_realtime_event(
            "alert.created" if is_new else "alert.updated",
            {
                "alert_id": alert_obj.id,
                "asset_id": asset.id,
                "asset_code": asset.asset_code,
                "alert_type": alert_obj.alert_type,
                "severity": alert_obj.severity,
                "status": alert_obj.status,
            },
        )

    return {
        "prediction": prediction.to_dict(include_explanation=True),
        "alerts_processed": alerts_created_or_updated,
        "contains_simulated_readings": contains_simulated,
        "telemetry_origin": "SIMULATED" if contains_simulated else "LIVE_OR_UPLOADED",
    }


def list_predictions_for_asset(asset_id: int, limit: int = 50) -> list[Prediction]:
    """Return historical predictions for an existing asset ordered newest-first."""
    get_asset_or_404(asset_id)
    bounded = max(1, min(limit, 500))
    return (
        Prediction.query.filter_by(asset_id=asset_id)
        .order_by(Prediction.created_at.desc(), Prediction.id.desc())
        .limit(bounded)
        .all()
    )


def get_latest_prediction_or_404(asset_id: int) -> Prediction:
    """Return the most recent prediction for an existing asset or raise 404."""
    get_asset_or_404(asset_id)
    prediction = (
        Prediction.query.filter_by(asset_id=asset_id)
        .order_by(Prediction.created_at.desc(), Prediction.id.desc())
        .first()
    )
    if prediction is None:
        raise APIError(
            f"No predictions have been generated yet for asset {asset_id}.",
            404,
            "PREDICTION_NOT_FOUND",
        )
    return prediction
