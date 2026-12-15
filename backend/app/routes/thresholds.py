from typing import Optional

from flask import Blueprint, g, request

from app.services import threshold_service
from app.utils.decorators import role_required
from app.utils.errors import APIError
from app.utils.responses import api_success

thresholds_bp = Blueprint("thresholds", __name__, url_prefix="/api/thresholds")


def _parse_optional_int(name: str) -> Optional[int]:
    raw_value = request.args.get(name)
    if raw_value is None or raw_value == "":
        return None
    try:
        return int(raw_value)
    except ValueError as exc:
        raise APIError(f"{name} must be an integer.", 400, "VALIDATION_ERROR") from exc


def _parse_optional_bool(name: str) -> Optional[bool]:
    raw_value = request.args.get(name)
    if raw_value is None or raw_value == "":
        return None
    normalized = raw_value.strip().lower()
    if normalized in ("true", "1", "yes"):
        return True
    if normalized in ("false", "0", "no"):
        return False
    raise APIError(f"{name} must be true or false.", 400, "VALIDATION_ERROR")


@thresholds_bp.post("")
@role_required("ADMIN")
def create_threshold():
    """Create a per-asset or asset-type sensor threshold (ADMIN only)."""
    payload = request.get_json(silent=True)
    if payload is None:
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")

    threshold = threshold_service.create_threshold(payload, g.current_user)
    return api_success(
        data={"threshold": threshold.to_dict(include_audits=True)},
        message="Sensor threshold created successfully.",
        status_code=201,
    )


@thresholds_bp.get("")
@role_required("ADMIN")
def list_thresholds():
    """List configured per-asset and asset-type thresholds (ADMIN only)."""
    asset_id = _parse_optional_int("asset_id")
    enabled = _parse_optional_bool("enabled")
    is_demo_default = _parse_optional_bool("is_demo_default")

    thresholds = threshold_service.list_thresholds(
        asset_id=asset_id,
        asset_type=request.args.get("asset_type"),
        sensor_type=request.args.get("sensor_type"),
        enabled=enabled,
        scope=request.args.get("scope"),
        is_demo_default=is_demo_default,
    )
    return api_success(
        data={"thresholds": [t.to_dict() for t in thresholds]},
        message="Sensor thresholds retrieved successfully.",
        meta={"count": len(thresholds)},
    )


@thresholds_bp.get("/effective/<int:asset_id>")
@role_required("ADMIN")
def get_effective_asset_thresholds(asset_id: int):
    """Resolve active threshold configuration or missing status per sensor for an asset."""
    result = threshold_service.get_asset_effective_thresholds(asset_id)
    return api_success(
        data=result,
        message="Effective asset thresholds resolved successfully.",
    )


@thresholds_bp.get("/audits")
@role_required("ADMIN")
def list_threshold_audits():
    """List immutable threshold configuration change audit history (ADMIN only)."""
    threshold_id = _parse_optional_int("threshold_id")
    asset_id = _parse_optional_int("asset_id")
    limit = _parse_optional_int("limit") or 100

    audits = threshold_service.list_threshold_audits(
        threshold_id=threshold_id,
        asset_id=asset_id,
        sensor_type=request.args.get("sensor_type"),
        limit=limit,
    )
    return api_success(
        data={"audits": [a.to_dict() for a in audits]},
        message="Threshold audit history retrieved successfully.",
        meta={"count": len(audits)},
    )


@thresholds_bp.post("/demo-defaults")
@role_required("ADMIN")
def seed_demo_defaults():
    """Populate clearly labelled UCI Dataset 447 demonstration defaults for an asset_type."""
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")

    asset_type = payload.get("asset_type") or "HYDRAULIC_PUMP"
    if not isinstance(asset_type, str) or not asset_type.strip():
        raise APIError("asset_type must be a non-empty string.", 400, "VALIDATION_ERROR")

    created_count = threshold_service.seed_demo_thresholds(
        asset_type=asset_type,
        actor_user_id=g.current_user.id,
    )
    return api_success(
        data={
            "asset_type": asset_type.strip().upper(),
            "created_count": created_count,
            "is_demo_default": True,
            "config_source": "UCI_DATASET_447_DEMO",
        },
        message="UCI dataset demonstration thresholds populated idempotently.",
        status_code=201 if created_count > 0 else 200,
    )


@thresholds_bp.get("/<int:threshold_id>")
@role_required("ADMIN")
def get_threshold(threshold_id: int):
    """Retrieve a threshold configuration and its audit history (ADMIN only)."""
    threshold = threshold_service.get_threshold_or_404(threshold_id)
    return api_success(
        data={"threshold": threshold.to_dict(include_audits=True)},
        message="Sensor threshold retrieved successfully.",
    )


@thresholds_bp.route("/<int:threshold_id>", methods=["PATCH", "PUT"])
@role_required("ADMIN")
def update_threshold(threshold_id: int):
    """Update a sensor threshold configuration and append audit history (ADMIN only)."""
    payload = request.get_json(silent=True)
    if payload is None:
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")

    threshold = threshold_service.update_threshold(threshold_id, payload, g.current_user)
    return api_success(
        data={"threshold": threshold.to_dict(include_audits=True)},
        message="Sensor threshold updated successfully.",
    )


@thresholds_bp.post("/<int:threshold_id>/deactivate")
@thresholds_bp.delete("/<int:threshold_id>")
@role_required("ADMIN")
def deactivate_threshold(threshold_id: int):
    """Deactivate a threshold without deleting historical alerts or audit logs."""
    payload = request.get_json(silent=True)
    reason = payload.get("reason") if isinstance(payload, dict) else None
    threshold, changed = threshold_service.set_threshold_enabled(
        threshold_id=threshold_id,
        enabled=False,
        current_user=g.current_user,
        reason=reason,
    )
    return api_success(
        data={"threshold": threshold.to_dict(include_audits=True), "changed": changed},
        message=(
            "Sensor threshold deactivated successfully."
            if changed
            else "Sensor threshold is already deactivated."
        ),
    )


@thresholds_bp.post("/<int:threshold_id>/activate")
@role_required("ADMIN")
def activate_threshold(threshold_id: int):
    """Re-activate a previously deactivated threshold configuration."""
    payload = request.get_json(silent=True)
    reason = payload.get("reason") if isinstance(payload, dict) else None
    threshold, changed = threshold_service.set_threshold_enabled(
        threshold_id=threshold_id,
        enabled=True,
        current_user=g.current_user,
        reason=reason,
    )
    return api_success(
        data={"threshold": threshold.to_dict(include_audits=True), "changed": changed},
        message=(
            "Sensor threshold activated successfully."
            if changed
            else "Sensor threshold is already active."
        ),
    )


@thresholds_bp.get("/<int:threshold_id>/audits")
@role_required("ADMIN")
def get_threshold_audits(threshold_id: int):
    """Retrieve immutable change history for a single threshold configuration."""
    limit = _parse_optional_int("limit") or 100
    audits = threshold_service.list_threshold_audits(
        threshold_id=threshold_id,
        limit=limit,
    )
    return api_success(
        data={"audits": [a.to_dict() for a in audits]},
        message="Threshold audit history retrieved successfully.",
        meta={"count": len(audits)},
    )
