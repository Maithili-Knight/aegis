"""Controlled ML retraining, verified maintenance outcome governance, and model lifecycle service."""

from __future__ import annotations

import json
import math
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import numpy as np
from flask import current_app

from app.extensions import db
from app.models.maintenance_outcome import VALID_OUTCOME_CATEGORIES, MaintenanceOutcome
from app.models.ml_model_version import MLModelVersion
from app.models.ml_training_run import MLTrainingRun
from app.models.prediction import Prediction
from app.models.sensor_reading import SensorReading
from app.models.user import User
from app.models.work_order import WorkOrder
from app.services.realtime_service import emit_realtime_event
from app.utils.datetime_utils import utc_now
from app.utils.errors import APIError
from app.utils.sensor_specs import SENSOR_SPECS

REPO_ROOT = Path(__file__).resolve().parents[3]
FEATURE_VERSION = "features-v1.0-55sel"


def _ensure_ml_importable() -> None:
    root_str = str(REPO_ROOT)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)


def _clear_ml_caches() -> None:
    _ensure_ml_importable()
    try:
        from ml.anomaly import load_anomaly_bundle
        from ml.explain import load_explainer_bundle

        load_explainer_bundle.cache_clear()
        load_anomaly_bundle.cache_clear()
    except Exception:
        pass


def _models_dir() -> Path:
    return Path(current_app.config["ML_MODELS_DIR"])


def _processed_dir() -> Path:
    override = current_app.config.get("ML_PROCESSED_DIR")
    if override:
        return Path(override)
    return REPO_ROOT / "ml" / "data" / "processed"


def ensure_baseline_model_registered() -> Optional[MLModelVersion]:
    """Idempotently register the baseline active model from model_registry.json if missing."""
    existing_active = MLModelVersion.query.filter_by(is_active=True).first()
    if existing_active is not None:
        return existing_active

    models_dir = _models_dir()
    reg_path = models_dir / "model_registry.json"
    if not reg_path.exists():
        return None

    registry = json.loads(reg_path.read_text(encoding="utf-8"))
    active_ver = registry.get("active_version", "v1.0.0")
    existing = MLModelVersion.query.filter_by(version=active_ver).first()
    if existing is not None:
        existing.is_active = True
        existing.status = "ACTIVE"
        db.session.commit()
        return existing

    meta_path = models_dir / active_ver / "training_metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    rec_name = meta.get("recommended_model", "hist_gradient_boosting")
    model_info = (meta.get("models") or {}).get(rec_name, {})

    baseline_metrics = {
        "cv_oof": (model_info.get("cv") or {}).get("oof_overall"),
        "uci_heldout": model_info.get("test_overall"),
        "uci_steady": model_info.get("test_steady"),
    }

    row = MLModelVersion(
        version=active_ver,
        parent_version=None,
        training_run_id=None,
        dataset_version="ds-uci447-base1762",
        feature_version=FEATURE_VERSION,
        model_family=rec_name,
        artifact_path=f"models/{active_ver}/{rec_name}.joblib",
        status="ACTIVE",
        is_active=True,
        metrics=baseline_metrics,
        promoted_at=utc_now(),
    )
    db.session.add(row)
    db.session.commit()
    return row


def get_active_model_version_name() -> Optional[str]:
    """Return active model version from DB governance registry when initialized."""
    active = MLModelVersion.query.filter_by(is_active=True).first()
    if active is not None:
        return active.version
    return None


def _compute_outcome_feature_snapshot(work_order: WorkOrder) -> dict[str, Any]:
    """Aggregate pre-completion telemetry for a work order without mutating live readings."""
    cutoff = work_order.completed_at or work_order.updated_at or utc_now()
    if cutoff.tzinfo is None:
        cutoff = cutoff.replace(tzinfo=timezone.utc)

    readings = (
        SensorReading.query.filter(
            SensorReading.asset_id == work_order.asset_id,
            SensorReading.timestamp <= cutoff,
        )
        .order_by(SensorReading.timestamp.desc(), SensorReading.id.desc())
        .limit(500)
        .all()
    )

    if not readings:
        return {
            "reading_count": 0,
            "distinct_sensor_count": 0,
            "window_start": None,
            "window_end": None,
            "contains_simulated": False,
            "data_quality_status": "INSUFFICIENT_DATA",
            "feature_snapshot": None,
        }

    grouped: dict[str, list[float]] = {}
    timestamps: list[datetime] = []
    contains_simulated = False
    for row in readings:
        val = float(row.value)
        if not math.isfinite(val):
            continue
        grouped.setdefault(row.sensor_type, []).append(val)
        ts = row.timestamp.replace(tzinfo=timezone.utc) if row.timestamp.tzinfo is None else row.timestamp.astimezone(timezone.utc)
        timestamps.append(ts)
        if row.is_simulated or (row.source or "").startswith("simulator"):
            contains_simulated = True

    n_valid = sum(len(v) for v in grouped.values())
    n_distinct = len(grouped)
    if n_valid < 3 or n_distinct < 2:
        return {
            "reading_count": n_valid,
            "distinct_sensor_count": n_distinct,
            "window_start": min(timestamps) if timestamps else None,
            "window_end": max(timestamps) if timestamps else None,
            "contains_simulated": contains_simulated,
            "data_quality_status": "INSUFFICIENT_DATA",
            "feature_snapshot": None,
        }

    snapshot: dict[str, Optional[float]] = {}
    for sensor_name in SENSOR_SPECS:
        vals = grouped.get(sensor_name)
        if not vals:
            for stat in ("mean", "std", "min", "max", "rms", "range", "cv"):
                snapshot[f"{sensor_name}_{stat}"] = None
            continue
        arr = np.asarray(vals, dtype=np.float64)
        mean_v = float(np.mean(arr))
        std_v = float(np.std(arr, ddof=0))
        min_v = float(np.min(arr))
        max_v = float(np.max(arr))
        rms_v = float(np.sqrt(np.mean(np.square(arr))))
        range_v = max_v - min_v
        cv_v = (std_v / abs(mean_v)) if abs(mean_v) > 1e-9 else 0.0
        snapshot[f"{sensor_name}_mean"] = round(mean_v, 6)
        snapshot[f"{sensor_name}_std"] = round(std_v, 6)
        snapshot[f"{sensor_name}_min"] = round(min_v, 6)
        snapshot[f"{sensor_name}_max"] = round(max_v, 6)
        snapshot[f"{sensor_name}_rms"] = round(rms_v, 6)
        snapshot[f"{sensor_name}_range"] = round(range_v, 6)
        snapshot[f"{sensor_name}_cv"] = round(cv_v, 6)

    quality = "VALID" if n_distinct >= len(SENSOR_SPECS) else "PARTIAL_IMPUTED"
    return {
        "reading_count": n_valid,
        "distinct_sensor_count": n_distinct,
        "window_start": min(timestamps),
        "window_end": max(timestamps),
        "contains_simulated": contains_simulated,
        "data_quality_status": quality,
        "feature_snapshot": snapshot,
    }


def verify_work_order_outcome(
    payload: dict[str, Any],
    current_user: User,
) -> MaintenanceOutcome:
    """Record an explicit engineering outcome verification on a COMPLETED work order."""
    if not isinstance(payload, dict):
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")

    raw_wo_id = payload.get("work_order_id")
    if isinstance(raw_wo_id, bool) or not isinstance(raw_wo_id, int):
        raise APIError("work_order_id must be an integer.", 400, "VALIDATION_ERROR")

    work_order = db.session.get(WorkOrder, raw_wo_id)
    if work_order is None:
        raise APIError(f"Work order {raw_wo_id} not found.", 404, "WORK_ORDER_NOT_FOUND")

    if work_order.status != "COMPLETED":
        raise APIError(
            "Maintenance outcome verification is only permitted on COMPLETED work orders.",
            400,
            "WORK_ORDER_NOT_COMPLETED",
        )

    if MaintenanceOutcome.query.filter_by(work_order_id=work_order.id).first() is not None:
        raise APIError(
            f"Work order {work_order.id} already has a verified maintenance outcome.",
            409,
            "OUTCOME_ALREADY_VERIFIED",
        )

    raw_cat = (payload.get("outcome_category") or "").strip().upper()
    if raw_cat not in VALID_OUTCOME_CATEGORIES:
        raise APIError(
            f"outcome_category must be one of: {', '.join(VALID_OUTCOME_CATEGORIES)}.",
            400,
            "VALIDATION_ERROR",
        )

    notes = payload.get("verification_notes")
    if not isinstance(notes, str) or not notes.strip():
        raise APIError("verification_notes must be a non-empty string.", 400, "VALIDATION_ERROR")
    notes = notes.strip()

    raw_label = payload.get("verified_leakage_class")
    if raw_label is not None and (isinstance(raw_label, bool) or raw_label not in (0, 1, 2)):
        raise APIError(
            "verified_leakage_class must be null or one of 0 (No Leakage), 1 (Weak Leakage), 2 (Severe Leakage).",
            400,
            "VALIDATION_ERROR",
        )

    raw_label_verified = payload.get("label_verified")
    if raw_label_verified is not None and not isinstance(raw_label_verified, bool):
        raise APIError("label_verified must be a boolean.", 400, "VALIDATION_ERROR")

    exclusion_reason: Optional[str] = None
    verified_label: Optional[int] = raw_label
    label_verified = False
    eligible = False

    if raw_cat == "CONFIRMED_FAILURE":
        if verified_label not in (1, 2):
            raise APIError(
                "CONFIRMED_FAILURE requires verified_leakage_class to be 1 (Weak Leakage) or 2 (Severe Leakage).",
                400,
                "VALIDATION_ERROR",
            )
        label_verified = True if raw_label_verified is None else raw_label_verified
        if not label_verified:
            exclusion_reason = "Engineering label_verified flag is false."
        else:
            eligible = True
    elif raw_cat == "CONFIRMED_NO_FAILURE":
        if verified_label is not None and verified_label != 0:
            raise APIError(
                "CONFIRMED_NO_FAILURE cannot carry a positive leakage label (must be 0 or omitted).",
                400,
                "VALIDATION_ERROR",
            )
        verified_label = 0
        label_verified = True if raw_label_verified is None else raw_label_verified
        if not label_verified:
            exclusion_reason = "Engineering label_verified flag is false."
        else:
            eligible = True
    elif raw_cat == "INCONCLUSIVE":
        verified_label = None
        label_verified = False
        eligible = False
        exclusion_reason = "Inconclusive outcome: root-cause condition not established."
    elif raw_cat == "PREVENTIVE_MAINTENANCE":
        verified_label = None
        label_verified = False
        eligible = False
        exclusion_reason = "Scheduled preventive maintenance excluded from fault training set."
    elif raw_cat == "CORRECTIVE_ACTION_PERFORMED":
        # Corrective action only enters training if engineer explicitly confirmed root-cause class + label_verified
        if raw_label_verified is True and verified_label in (0, 1, 2):
            label_verified = True
            eligible = True
        else:
            label_verified = False
            eligible = False
            exclusion_reason = (
                "Corrective action performed without explicit root-cause label verification."
            )

    telemetry_info = _compute_outcome_feature_snapshot(work_order)
    if eligible and telemetry_info["data_quality_status"] == "INSUFFICIENT_DATA":
        eligible = False
        exclusion_reason = (
            "Insufficient pre-maintenance sensor telemetry (requires >= 3 readings across >= 2 channels)."
        )

    latest_pred = (
        Prediction.query.filter_by(asset_id=work_order.asset_id)
        .order_by(Prediction.created_at.desc(), Prediction.id.desc())
        .first()
    )

    completed_day = (work_order.completed_at or utc_now()).strftime("%Y%m%d")
    operating_group = (
        str(payload.get("operating_group")).strip()[:120]
        if payload.get("operating_group")
        else f"asset{work_order.asset_id}_wo{work_order.id}_{completed_day}"
    )

    outcome = MaintenanceOutcome(
        work_order_id=work_order.id,
        asset_id=work_order.asset_id,
        prediction_id=latest_pred.id if latest_pred else None,
        outcome_category=raw_cat,
        verified_leakage_class=verified_label,
        label_verified=label_verified,
        eligible_for_training=eligible,
        exclusion_reason=exclusion_reason,
        verification_notes=notes,
        operating_group=operating_group,
        telemetry_window_start=telemetry_info["window_start"],
        telemetry_window_end=telemetry_info["window_end"],
        reading_count=telemetry_info["reading_count"],
        distinct_sensor_count=telemetry_info["distinct_sensor_count"],
        contains_simulated=telemetry_info["contains_simulated"],
        data_quality_status=telemetry_info["data_quality_status"],
        feature_snapshot=telemetry_info["feature_snapshot"],
        verified_by=current_user.id,
        verified_at=utc_now(),
    )
    db.session.add(outcome)
    db.session.commit()
    return outcome


def list_outcomes_and_pending() -> dict[str, Any]:
    """Return verified MaintenanceOutcomes alongside unverified COMPLETED work orders."""
    outcomes = (
        MaintenanceOutcome.query.order_by(
            MaintenanceOutcome.created_at.desc(), MaintenanceOutcome.id.desc()
        )
        .limit(200)
        .all()
    )
    verified_wo_ids = {o.work_order_id for o in outcomes}

    completed_wos = (
        WorkOrder.query.filter_by(status="COMPLETED")
        .order_by(WorkOrder.completed_at.desc(), WorkOrder.id.desc())
        .limit(100)
        .all()
    )
    pending = [wo.to_dict(include_logs=False) for wo in completed_wos if wo.id not in verified_wo_ids]

    return {
        "outcomes": [o.to_dict(include_features=False) for o in outcomes],
        "pending_completed_work_orders": pending,
    }


def _next_candidate_version() -> str:
    versions = [m.version for m in MLModelVersion.query.all()]
    max_minor = 0
    for ver in versions:
        match = re.match(r"^v1\.(\d+)\.0$", ver.strip())
        if match:
            max_minor = max(max_minor, int(match.group(1)))
    return f"v1.{max_minor + 1}.0"


def trigger_controlled_retraining(
    payload: dict[str, Any],
    current_user: User,
) -> dict[str, Any]:
    """Evaluate verified candidates and train a candidate model without auto-promoting it."""
    ensure_baseline_model_registered()
    opts = payload if isinstance(payload, dict) else {}
    include_simulated = bool(opts.get("include_simulated", False))
    min_new_samples = int(opts.get("min_new_samples", 6))
    min_distinct_classes = int(opts.get("min_distinct_classes", 2))

    if min_new_samples < 3 or min_new_samples > 500:
        raise APIError("min_new_samples must be between 3 and 500.", 400, "VALIDATION_ERROR")

    all_outcomes = MaintenanceOutcome.query.all()
    eligible_rows = [o for o in all_outcomes if o.eligible_for_training and o.verified_leakage_class is not None]
    skipped_simulated = 0
    if not include_simulated:
        filtered = []
        for o in eligible_rows:
            if o.contains_simulated:
                skipped_simulated += 1
            else:
                filtered.append(o)
        selected_rows = filtered
    else:
        selected_rows = eligible_rows

    active_row = ensure_baseline_model_registered()
    base_version = active_row.version if active_row else "v1.0.0"
    candidate_version = _next_candidate_version()

    candidates_payload = [
        {
            "outcome_id": o.id,
            "work_order_id": o.work_order_id,
            "asset_id": o.asset_id,
            "verified_leakage_class": int(o.verified_leakage_class),
            "operating_group": o.operating_group,
            "contains_simulated": bool(o.contains_simulated),
            "feature_snapshot": o.feature_snapshot or {},
        }
        for o in selected_rows
    ]

    _ensure_ml_importable()
    from ml.retrain import execute_controlled_retraining

    processed_dir = _processed_dir()
    if not (processed_dir / "train.csv").exists() or not (processed_dir / "test.csv").exists():
        raise APIError(
            "Processed UCI base training splits (train.csv / test.csv) are unavailable.",
            503,
            "DATASET_UNAVAILABLE",
        )

    retrain_res = execute_controlled_retraining(
        processed_dir=processed_dir,
        models_dir=_models_dir(),
        verified_candidates=candidates_payload,
        base_version=base_version,
        candidate_version=candidate_version,
        min_new_samples=min_new_samples,
        min_distinct_classes=min_distinct_classes,
        random_state=42,
        n_cv_splits=5,
    )

    candidate_summary = retrain_res["candidate_summary"]
    candidate_summary["total_verified_outcomes_recorded"] = len(all_outcomes)
    candidate_summary["excluded_non_eligible_outcomes"] = sum(
        1 for o in all_outcomes if not o.eligible_for_training
    )
    candidate_summary["skipped_simulated_due_to_policy"] = skipped_simulated
    candidate_summary["include_simulated_policy"] = include_simulated

    run_code = f"RUN-{utc_now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
    training_run = MLTrainingRun(
        run_code=run_code,
        triggered_by=current_user.id,
        base_model_version=base_version,
        candidate_model_version=retrain_res["candidate_model_version"],
        dataset_version=retrain_res["dataset_version"],
        feature_version=retrain_res["feature_version"],
        status=retrain_res["status"],
        split_strategy=retrain_res["split_strategy"],
        candidate_summary=candidate_summary,
        metrics=retrain_res["metrics"],
        validation_passed=bool(retrain_res["validation_passed"]),
        validation_gates=retrain_res["validation_gates"],
        comparison_summary=retrain_res["comparison_summary"],
        artifact_dir=retrain_res["artifact_dir"],
    )
    db.session.add(training_run)
    db.session.flush()

    created_version: Optional[MLModelVersion] = None
    if retrain_res["candidate_model_version"]:
        ver_status = "CANDIDATE" if retrain_res["validation_passed"] else "REJECTED"
        created_version = MLModelVersion(
            version=retrain_res["candidate_model_version"],
            parent_version=base_version,
            training_run_id=training_run.id,
            dataset_version=retrain_res["dataset_version"],
            feature_version=retrain_res["feature_version"],
            model_family="hist_gradient_boosting",
            artifact_path=f"models/{retrain_res['candidate_model_version']}/hist_gradient_boosting.joblib",
            status=ver_status,
            is_active=False,
            metrics=retrain_res["metrics"]["candidate"] if retrain_res["metrics"] else None,
        )
        db.session.add(created_version)

    db.session.commit()

    emit_realtime_event(
        "model.retrained",
        {
            "run_code": training_run.run_code,
            "status": training_run.status,
            "base_model_version": training_run.base_model_version,
            "candidate_model_version": training_run.candidate_model_version,
            "validation_passed": training_run.validation_passed,
        },
    )

    return {
        "training_run": training_run.to_dict(),
        "candidate_model": created_version.to_dict() if created_version else None,
        "message": retrain_res["message"],
    }


def approve_candidate_model(
    version: str,
    notes: str,
    current_user: User,
) -> dict[str, Any]:
    """Explicit ADMIN approval required before promoting a validated candidate to active production."""
    ensure_baseline_model_registered()
    target = MLModelVersion.query.filter_by(version=version).first()
    if target is None:
        raise APIError(f"Model version '{version}' not found.", 404, "MODEL_VERSION_NOT_FOUND")

    if target.is_active:
        raise APIError(f"Model version '{version}' is already active.", 400, "ALREADY_ACTIVE")

    if target.status == "REJECTED":
        raise APIError(
            f"Model version '{version}' failed validation or was rejected and cannot be promoted.",
            422,
            "VALIDATION_GATES_FAILED",
        )

    run = db.session.get(MLTrainingRun, target.training_run_id) if target.training_run_id else None
    if run is not None and not run.validation_passed:
        raise APIError(
            f"Candidate '{version}' did not pass required evaluation gates.",
            422,
            "VALIDATION_GATES_FAILED",
        )

    models_dir = _models_dir()
    if not (models_dir / version / "hist_gradient_boosting.joblib").exists():
        raise APIError(
            f"Artifacts for model version '{version}' are missing on disk.",
            503,
            "MODEL_UNAVAILABLE",
        )

    previous_active = MLModelVersion.query.filter_by(is_active=True).all()
    now = utc_now()
    for prev in previous_active:
        prev.is_active = False
        if prev.status == "ACTIVE":
            prev.status = "ARCHIVED"

    target.is_active = True
    target.status = "ACTIVE"
    target.promoted_by = current_user.id
    target.promoted_at = now

    if run is not None:
        run.status = "PROMOTED"
        run.approved_by = current_user.id
        run.approved_at = now
        run.approval_notes = (notes or "Approved by ADMIN after held-out evaluation review.").strip()

    db.session.commit()

    _ensure_ml_importable()
    from ml.retrain import set_active_registry_version

    set_active_registry_version(models_dir, version)
    current_app.config["ML_MODEL_VERSION"] = version
    _clear_ml_caches()

    emit_realtime_event(
        "model.promoted",
        {
            "version": target.version,
            "previous_version": previous_active[0].version if previous_active else None,
            "promoted_by": current_user.name,
        },
    )

    return {
        "active_model": target.to_dict(),
        "training_run": run.to_dict() if run else None,
    }


def reject_candidate_model(
    version: str,
    notes: str,
    current_user: User,
) -> dict[str, Any]:
    """Reject a candidate model version cleanly so it cannot be promoted."""
    target = MLModelVersion.query.filter_by(version=version).first()
    if target is None:
        raise APIError(f"Model version '{version}' not found.", 404, "MODEL_VERSION_NOT_FOUND")
    if target.is_active:
        raise APIError("Cannot reject the currently active model; use rollback instead.", 400, "INVALID_OPERATION")

    target.status = "REJECTED"
    run = db.session.get(MLTrainingRun, target.training_run_id) if target.training_run_id else None
    if run is not None:
        run.status = "REJECTED"
        run.approved_by = current_user.id
        run.approved_at = utc_now()
        run.approval_notes = (notes or "Rejected during review.").strip()
    db.session.commit()
    return {"model": target.to_dict(), "training_run": run.to_dict() if run else None}


def rollback_to_model_version(
    version: str,
    notes: str,
    current_user: User,
) -> dict[str, Any]:
    """Roll back the active production model to an earlier verified model version."""
    ensure_baseline_model_registered()
    target = MLModelVersion.query.filter_by(version=version).first()
    if target is None:
        raise APIError(f"Model version '{version}' not found.", 404, "MODEL_VERSION_NOT_FOUND")
    if target.is_active:
        raise APIError(f"Model version '{version}' is already the active version.", 400, "ALREADY_ACTIVE")
    if target.status == "REJECTED":
        raise APIError(
            f"Cannot roll back to rejected version '{version}'.",
            422,
            "VALIDATION_GATES_FAILED",
        )

    models_dir = _models_dir()
    if not (models_dir / version / f"{target.model_family}.joblib").exists():
        raise APIError(
            f"Artifacts for rollback target '{version}' are missing on disk.",
            503,
            "MODEL_UNAVAILABLE",
        )

    now = utc_now()
    previous_active = MLModelVersion.query.filter_by(is_active=True).all()
    for prev in previous_active:
        prev.is_active = False
        prev.status = "ROLLED_BACK"
        if prev.training_run_id:
            prev_run = db.session.get(MLTrainingRun, prev.training_run_id)
            if prev_run and prev_run.status == "PROMOTED":
                prev_run.status = "ROLLED_BACK"
                prev_run.approval_notes = (
                    (notes or f"Rolled back to {version} by {current_user.name}.").strip()
                )

    target.is_active = True
    target.status = "ACTIVE"
    target.promoted_by = current_user.id
    target.promoted_at = now
    db.session.commit()

    _ensure_ml_importable()
    from ml.retrain import set_active_registry_version

    set_active_registry_version(models_dir, version)
    current_app.config["ML_MODEL_VERSION"] = version
    _clear_ml_caches()

    emit_realtime_event(
        "model.rolled_back",
        {
            "active_version": target.version,
            "rolled_back_from": previous_active[0].version if previous_active else None,
            "actor": current_user.name,
        },
    )

    return {
        "active_model": target.to_dict(),
        "rolled_back_from": previous_active[0].version if previous_active else None,
    }


def get_ml_governance_overview() -> dict[str, Any]:
    """Return active version, version registry, training runs, and candidate readiness."""
    active = ensure_baseline_model_registered()
    versions = (
        MLModelVersion.query.order_by(MLModelVersion.created_at.desc(), MLModelVersion.id.desc())
        .all()
    )
    runs = (
        MLTrainingRun.query.order_by(MLTrainingRun.created_at.desc(), MLTrainingRun.id.desc())
        .limit(30)
        .all()
    )
    outcomes = MaintenanceOutcome.query.all()
    eligible_non_sim = [
        o for o in outcomes if o.eligible_for_training and not o.contains_simulated
    ]
    eligible_all = [o for o in outcomes if o.eligible_for_training]

    return {
        "active_model": active.to_dict() if active else None,
        "versions": [v.to_dict() for v in versions],
        "training_runs": [r.to_dict() for r in runs],
        "readiness": {
            "total_verified_outcomes": len(outcomes),
            "eligible_non_simulated": len(eligible_non_sim),
            "eligible_including_simulated": len(eligible_all),
            "min_recommended_outcomes": 6,
            "min_distinct_classes": 2,
            "production_retraining_recommended": len(eligible_non_sim) >= 6
            and len({o.verified_leakage_class for o in eligible_non_sim}) >= 2,
            "demo_retraining_ready": len(eligible_all) >= 6
            and len({o.verified_leakage_class for o in eligible_all}) >= 2,
            "by_category": {
                cat: sum(1 for o in outcomes if o.outcome_category == cat)
                for cat in VALID_OUTCOME_CATEGORIES
            },
        },
    }
