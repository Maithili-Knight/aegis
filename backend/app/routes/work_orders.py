from typing import Optional

from flask import Blueprint, g, request

from app.services import work_order_service
from app.utils.decorators import role_required
from app.utils.errors import APIError
from app.utils.responses import api_success

work_orders_bp = Blueprint("work_orders", __name__, url_prefix="/api/work-orders")


def _parse_optional_int_param(name: str) -> Optional[int]:
    raw_value = request.args.get(name)
    if raw_value is None or raw_value == "":
        return None
    try:
        return int(raw_value)
    except ValueError as exc:
        raise APIError(f"{name} must be an integer.", 400, "VALIDATION_ERROR") from exc


@work_orders_bp.post("")
@role_required("ADMIN", "MAINTENANCE_MANAGER")
def create_work_order():
    """Create a maintenance work order from an asset or active alert."""
    payload = request.get_json(silent=True)
    if payload is None:
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")

    work_order = work_order_service.create_work_order(payload, g.current_user)
    return api_success(
        data={"work_order": work_order.to_dict(include_logs=True)},
        message="Work order created successfully.",
        status_code=201,
    )


@work_orders_bp.get("")
@role_required("ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN")
def list_work_orders():
    """List work orders filtered by query parameters and role scope."""
    asset_id = _parse_optional_int_param("asset_id")
    alert_id = _parse_optional_int_param("alert_id")
    assigned_to = _parse_optional_int_param("assigned_to")
    limit = _parse_optional_int_param("limit") or 100

    work_orders = work_order_service.list_work_orders(
        current_user=g.current_user,
        status=request.args.get("status"),
        priority=request.args.get("priority"),
        asset_id=asset_id,
        alert_id=alert_id,
        assigned_to=assigned_to,
        limit=limit,
    )
    return api_success(
        data={"work_orders": [wo.to_dict() for wo in work_orders]},
        message="Work orders retrieved successfully.",
        meta={"count": len(work_orders)},
    )


@work_orders_bp.get("/<int:work_order_id>")
@role_required("ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN")
def get_work_order(work_order_id: int):
    """Retrieve a single work order and its maintenance history."""
    work_order = work_order_service.get_work_order_for_user(work_order_id, g.current_user)
    return api_success(
        data={"work_order": work_order.to_dict(include_logs=True)},
        message="Work order retrieved successfully.",
    )


@work_orders_bp.patch("/<int:work_order_id>")
@role_required("ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN")
def patch_work_order(work_order_id: int):
    """Update work order assignment, priority, due date, description, or status."""
    payload = request.get_json(silent=True)
    if payload is None:
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")

    work_order = work_order_service.update_work_order(
        work_order_id, payload, g.current_user
    )
    return api_success(
        data={"work_order": work_order.to_dict(include_logs=True)},
        message="Work order updated successfully.",
    )


@work_orders_bp.post("/<int:work_order_id>/logs")
@role_required("ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN")
def create_work_order_log(work_order_id: int):
    """Append an immutable maintenance log note or repair action."""
    payload = request.get_json(silent=True)
    if payload is None:
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")

    log_entry = work_order_service.add_maintenance_log(
        work_order_id, payload, g.current_user
    )
    return api_success(
        data={"log": log_entry.to_dict()},
        message="Maintenance log recorded successfully.",
        status_code=201,
    )


@work_orders_bp.get("/<int:work_order_id>/logs")
@role_required("ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN")
def get_work_order_logs(work_order_id: int):
    """Retrieve immutable chronological maintenance logs for a work order."""
    logs = work_order_service.list_maintenance_logs(work_order_id, g.current_user)
    return api_success(
        data={"logs": [entry.to_dict() for entry in logs]},
        message="Maintenance logs retrieved successfully.",
        meta={"count": len(logs)},
    )
