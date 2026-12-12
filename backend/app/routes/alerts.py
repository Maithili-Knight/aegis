from flask import Blueprint, request

from app.services import alert_service
from app.utils.decorators import role_required
from app.utils.errors import APIError
from app.utils.responses import api_success

alerts_bp = Blueprint("alerts", __name__, url_prefix="/api/alerts")


@alerts_bp.get("")
@role_required("ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN")
def get_alerts():
    """List alerts with optional asset_id, status, and severity filters."""
    raw_asset_id = request.args.get("asset_id")
    asset_id = None
    if raw_asset_id is not None and raw_asset_id != "":
        try:
            asset_id = int(raw_asset_id)
        except ValueError as exc:
            raise APIError("asset_id must be an integer.", 400, "VALIDATION_ERROR") from exc

    alerts = alert_service.list_alerts(
        asset_id=asset_id,
        status=request.args.get("status"),
        severity=request.args.get("severity"),
    )
    return api_success(
        data={"alerts": [a.to_dict() for a in alerts]},
        message="Alerts retrieved successfully.",
        meta={"count": len(alerts)},
    )


@alerts_bp.get("/<int:alert_id>")
@role_required("ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN")
def get_alert(alert_id: int):
    """Retrieve a single alert by ID."""
    alert = alert_service.get_alert_or_404(alert_id)
    return api_success(
        data={"alert": alert.to_dict()},
        message="Alert retrieved successfully.",
    )


@alerts_bp.patch("/<int:alert_id>")
@role_required("ADMIN", "MAINTENANCE_MANAGER")
def patch_alert(alert_id: int):
    """Update alert status (ADMIN or MAINTENANCE_MANAGER)."""
    payload = request.get_json(silent=True)
    if payload is None:
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")

    alert = alert_service.update_alert_status(alert_id, payload)
    return api_success(
        data={"alert": alert.to_dict()},
        message="Alert updated successfully.",
    )
