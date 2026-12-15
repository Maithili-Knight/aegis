from datetime import date, timedelta
from typing import Any, Optional

from sqlalchemy import func

from app.extensions import db
from app.models.alert import Alert
from app.models.asset import VALID_ASSET_STATUSES, VALID_CRITICALITIES, Asset
from app.models.maintenance_log import MaintenanceLog
from app.models.prediction import Prediction
from app.models.work_order import ACTIVE_WORK_ORDER_STATUSES, WorkOrder
from app.utils.datetime_utils import utc_now
from app.utils.errors import APIError


def _parse_installation_date(raw_date: Optional[Any]) -> Optional[date]:
    if raw_date is None or raw_date == "":
        return None
    if not isinstance(raw_date, str):
        raise APIError("installation_date must be an ISO date (YYYY-MM-DD).", 400, "VALIDATION_ERROR")
    try:
        return date.fromisoformat(raw_date.strip())
    except ValueError as exc:
        raise APIError(
            "installation_date must be formatted as YYYY-MM-DD.",
            400,
            "VALIDATION_ERROR",
        ) from exc


def list_assets(
    status: Optional[str] = None,
    criticality: Optional[str] = None,
    asset_type: Optional[str] = None,
) -> list[Asset]:
    """Query assets with optional filtering."""
    query = Asset.query
    if status:
        query = query.filter_by(status=status.strip().upper())
    if criticality:
        query = query.filter_by(criticality=criticality.strip().upper())
    if asset_type:
        query = query.filter_by(asset_type=asset_type.strip().upper())
    return query.order_by(Asset.id.asc()).all()


def get_asset_or_404(asset_id: int) -> Asset:
    """Fetch an asset by ID or raise a consistent 404 APIError."""
    if asset_id <= 0:
        raise APIError(f"Asset with id {asset_id} was not found.", 404, "ASSET_NOT_FOUND")
    asset = db.session.get(Asset, asset_id)
    if asset is None:
        raise APIError(f"Asset with id {asset_id} was not found.", 404, "ASSET_NOT_FOUND")
    return asset


def create_asset(data: dict[str, Any]) -> Asset:
    """Validate input, enforce unique asset_code, and register a new asset."""
    if not isinstance(data, dict):
        raise APIError("Request body must be a JSON object.", 400, "VALIDATION_ERROR")

    asset_code = (data.get("asset_code") or "").strip().upper()
    name = (data.get("name") or "").strip()
    asset_type = (data.get("asset_type") or "").strip().upper()
    location = (data.get("location") or "").strip()
    manufacturer = (data.get("manufacturer") or "").strip() or None
    model = (data.get("model") or "").strip() or None
    criticality = (data.get("criticality") or "MEDIUM").strip().upper()
    status = (data.get("status") or "OPERATIONAL").strip().upper()

    errors: dict[str, str] = {}
    if not asset_code:
        errors["asset_code"] = "asset_code is required."
    if not name:
        errors["name"] = "name is required."
    if not asset_type:
        errors["asset_type"] = "asset_type is required."
    if not location:
        errors["location"] = "location is required."
    if criticality not in VALID_CRITICALITIES:
        errors["criticality"] = f"criticality must be one of: {', '.join(VALID_CRITICALITIES)}."
    if status not in VALID_ASSET_STATUSES:
        errors["status"] = f"status must be one of: {', '.join(VALID_ASSET_STATUSES)}."

    if errors:
        raise APIError("Invalid asset payload.", 400, "VALIDATION_ERROR", details=errors)

    if Asset.query.filter_by(asset_code=asset_code).first() is not None:
        raise APIError(
            f"Asset code '{asset_code}' already exists.",
            409,
            "ASSET_CODE_EXISTS",
        )

    installation_date = _parse_installation_date(data.get("installation_date"))

    asset = Asset(
        asset_code=asset_code,
        name=name,
        asset_type=asset_type,
        location=location,
        manufacturer=manufacturer,
        model=model,
        installation_date=installation_date,
        criticality=criticality,
        status=status,
    )
    db.session.add(asset)
    db.session.commit()
    return asset


def update_asset(asset_id: int, data: dict[str, Any]) -> Asset:
    """Update mutable fields of an existing asset."""
    if not isinstance(data, dict):
        raise APIError("Request body must be a JSON object.", 400, "VALIDATION_ERROR")

    asset = get_asset_or_404(asset_id)

    if "asset_code" in data and data["asset_code"] is not None:
        new_code = str(data["asset_code"]).strip().upper()
        if not new_code:
            raise APIError("asset_code cannot be empty.", 400, "VALIDATION_ERROR")
        existing = Asset.query.filter_by(asset_code=new_code).first()
        if existing is not None and existing.id != asset.id:
            raise APIError(f"Asset code '{new_code}' already exists.", 409, "ASSET_CODE_EXISTS")
        asset.asset_code = new_code

    for field in ("name", "location"):
        if field in data and data[field] is not None:
            cleaned = str(data[field]).strip()
            if not cleaned:
                raise APIError(f"{field} cannot be empty.", 400, "VALIDATION_ERROR")
            setattr(asset, field, cleaned)

    if "asset_type" in data and data["asset_type"] is not None:
        cleaned_type = str(data["asset_type"]).strip().upper()
        if not cleaned_type:
            raise APIError("asset_type cannot be empty.", 400, "VALIDATION_ERROR")
        asset.asset_type = cleaned_type

    for optional_field in ("manufacturer", "model"):
        if optional_field in data:
            val = data[optional_field]
            setattr(asset, optional_field, str(val).strip() if val else None)

    if "installation_date" in data:
        asset.installation_date = _parse_installation_date(data["installation_date"])

    if "criticality" in data and data["criticality"] is not None:
        crit = str(data["criticality"]).strip().upper()
        if crit not in VALID_CRITICALITIES:
            raise APIError(
                f"criticality must be one of: {', '.join(VALID_CRITICALITIES)}.",
                400,
                "VALIDATION_ERROR",
            )
        asset.criticality = crit

    if "status" in data and data["status"] is not None:
        stat = str(data["status"]).strip().upper()
        if stat not in VALID_ASSET_STATUSES:
            raise APIError(
                f"status must be one of: {', '.join(VALID_ASSET_STATUSES)}.",
                400,
                "VALIDATION_ERROR",
            )
        asset.status = stat

    db.session.commit()
    return asset


def delete_asset(asset_id: int) -> None:
    """Delete an asset and its cascaded child records."""
    asset = get_asset_or_404(asset_id)
    db.session.delete(asset)
    db.session.commit()


RISK_FORMULA_DOC = (
    "risk_score (0-100) = condition_risk (0-45 from latest predicted class or status fallback) + "
    "anomaly_risk (0-20 from Isolation Forest anomaly_score) + "
    "criticality_risk (LOW=5, MEDIUM=10, HIGH=15, CRITICAL=20) + "
    "maintenance_history_risk (0-15 from open alerts, open work orders, and recent completed repairs)."
)

CRITICALITY_WEIGHTS = {
    "LOW": 5.0,
    "MEDIUM": 10.0,
    "HIGH": 15.0,
    "CRITICAL": 20.0,
}


def get_prioritized_assets() -> dict[str, Any]:
    """Rank all assets using a transparent maintenance risk scoring formula."""
    assets = Asset.query.order_by(Asset.id.asc()).all()
    if not assets:
        return {"formula": RISK_FORMULA_DOC, "assets": []}

    # Latest prediction per asset via window function
    ranked_preds = (
        db.session.query(
            Prediction.id.label("pred_id"),
            func.row_number()
            .over(
                partition_by=Prediction.asset_id,
                order_by=(Prediction.created_at.desc(), Prediction.id.desc()),
            )
            .label("rn"),
        )
        .subquery()
    )
    latest_preds = {
        p.asset_id: p
        for p in db.session.query(Prediction)
        .join(ranked_preds, Prediction.id == ranked_preds.c.pred_id)
        .filter(ranked_preds.c.rn == 1)
        .all()
    }

    open_alert_counts = dict(
        db.session.query(Alert.asset_id, func.count(Alert.id))
        .filter(Alert.status.in_(("OPEN", "ACKNOWLEDGED")))
        .group_by(Alert.asset_id)
        .all()
    )
    open_wo_counts = dict(
        db.session.query(WorkOrder.asset_id, func.count(WorkOrder.id))
        .filter(WorkOrder.status.in_(ACTIVE_WORK_ORDER_STATUSES))
        .group_by(WorkOrder.asset_id)
        .all()
    )
    recent_cutoff = utc_now() - timedelta(days=14)
    recent_completed_wo = dict(
        db.session.query(WorkOrder.asset_id, func.count(WorkOrder.id))
        .filter(WorkOrder.status == "COMPLETED", WorkOrder.completed_at >= recent_cutoff)
        .group_by(WorkOrder.asset_id)
        .all()
    )
    maint_log_counts = dict(
        db.session.query(WorkOrder.asset_id, func.count(MaintenanceLog.id))
        .join(MaintenanceLog, MaintenanceLog.work_order_id == WorkOrder.id)
        .group_by(WorkOrder.asset_id)
        .all()
    )

    prioritized: list[dict[str, Any]] = []
    for asset in assets:
        pred = latest_preds.get(asset.id)
        if pred is not None:
            cond_map = {0: 5.0, 1: 25.0, 2: 45.0}
            condition_pts = cond_map.get(pred.predicted_class, 15.0)
            anomaly_pts = round(
                (20.0 if pred.is_anomaly else 10.0) * float(pred.anomaly_score), 2
            )
        else:
            status_map = {
                "OPERATIONAL": 10.0,
                "UNDER_MAINTENANCE": 20.0,
                "WARNING": 25.0,
                "CRITICAL": 45.0,
                "DECOMMISSIONED": 0.0,
            }
            condition_pts = status_map.get(asset.status, 15.0)
            anomaly_pts = 0.0

        criticality_pts = CRITICALITY_WEIGHTS.get(asset.criticality, 10.0)

        n_open_alerts = int(open_alert_counts.get(asset.id, 0))
        n_open_wos = int(open_wo_counts.get(asset.id, 0))
        n_recent_done = int(recent_completed_wo.get(asset.id, 0))
        n_logs = int(maint_log_counts.get(asset.id, 0))

        alert_pressure = min(9.0, 3.0 * n_open_alerts)
        backlog_pressure = 4.0 if n_open_wos > 0 else 0.0
        unlogged_pressure = 2.0 if (n_open_alerts > 0 and n_logs == 0) else 0.0
        recent_credit = -2.0 if (n_recent_done > 0 and n_open_alerts == 0) else 0.0
        history_pts = round(
            max(0.0, min(15.0, alert_pressure + backlog_pressure + unlogged_pressure + recent_credit)),
            2,
        )

        total_score = round(
            min(100.0, condition_pts + anomaly_pts + criticality_pts + history_pts), 2
        )
        if total_score >= 75.0:
            tier = "CRITICAL"
        elif total_score >= 50.0:
            tier = "HIGH"
        elif total_score >= 25.0:
            tier = "MEDIUM"
        else:
            tier = "LOW"

        prioritized.append(
            {
                "asset": asset.to_dict(),
                "risk_score": total_score,
                "business_risk_score": total_score,
                "business_score_type": "BUSINESS_RISK_INDEX_0_100",
                "priority_tier": tier,
                "model_scores": (
                    {
                        "predicted_leakage_class": pred.predicted_class,
                        "predicted_condition": pred.predicted_condition,
                        "class_probabilities": pred.class_probabilities,
                        "derived_health_score": pred.health_score,
                        "anomaly_score": pred.anomaly_score,
                        "is_anomaly": pred.is_anomaly,
                        "score_type": "UN_CALIBRATED_ML_MODEL_OUTPUTS",
                    }
                    if pred
                    else None
                ),
                "latest_prediction": pred.to_dict(include_explanation=False) if pred else None,
                "risk_breakdown": {
                    "condition_risk": condition_pts,
                    "anomaly_risk": anomaly_pts,
                    "criticality_risk": criticality_pts,
                    "maintenance_history_risk": history_pts,
                    "open_alerts": n_open_alerts,
                    "open_work_orders": n_open_wos,
                    "recent_completed_work_orders": n_recent_done,
                    "maintenance_logs_count": n_logs,
                },
            }
        )

    prioritized.sort(
        key=lambda item: (
            -item["risk_score"],
            -CRITICALITY_WEIGHTS.get(item["asset"]["criticality"], 0.0),
            item["asset"]["id"],
        )
    )
    for rank_idx, item in enumerate(prioritized, start=1):
        item["priority_rank"] = rank_idx

    return {"formula": RISK_FORMULA_DOC, "assets": prioritized}
