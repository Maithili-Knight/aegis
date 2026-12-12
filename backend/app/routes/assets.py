from flask import Blueprint, request

from app.services import asset_service
from app.utils.decorators import role_required
from app.utils.errors import APIError
from app.utils.responses import api_success

assets_bp = Blueprint("assets", __name__, url_prefix="/api/assets")


def _get_json_body() -> dict:
    payload = request.get_json(silent=True)
    if payload is None:
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")
    return payload


@assets_bp.get("")
@role_required("ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN")
def list_assets():
    """List industrial assets with optional status/criticality/type filters."""
    assets = asset_service.list_assets(
        status=request.args.get("status"),
        criticality=request.args.get("criticality"),
        asset_type=request.args.get("asset_type"),
    )
    return api_success(
        data={"assets": [a.to_dict() for a in assets]},
        message="Assets retrieved successfully.",
        meta={"count": len(assets)},
    )


@assets_bp.post("")
@role_required("ADMIN")
def create_asset():
    """Register a new industrial asset (ADMIN only)."""
    asset = asset_service.create_asset(_get_json_body())
    return api_success(
        data={"asset": asset.to_dict()},
        message="Asset created successfully.",
        status_code=201,
    )


@assets_bp.get("/prioritized")
@role_required("ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN")
def list_prioritized_assets():
    """Return all assets ranked by transparent maintenance risk priority."""
    result = asset_service.get_prioritized_assets()
    return api_success(
        data=result,
        message="Prioritized assets retrieved successfully.",
        meta={"count": len(result["assets"])},
    )


@assets_bp.get("/<int:asset_id>")
@role_required("ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN")
def get_asset(asset_id: int):
    """Retrieve a single asset by ID."""
    asset = asset_service.get_asset_or_404(asset_id)
    return api_success(
        data={"asset": asset.to_dict()},
        message="Asset retrieved successfully.",
    )


@assets_bp.put("/<int:asset_id>")
@role_required("ADMIN")
def update_asset(asset_id: int):
    """Update an existing asset (ADMIN only)."""
    asset = asset_service.update_asset(asset_id, _get_json_body())
    return api_success(
        data={"asset": asset.to_dict()},
        message="Asset updated successfully.",
    )


@assets_bp.delete("/<int:asset_id>")
@role_required("ADMIN")
def delete_asset(asset_id: int):
    """Delete an asset (ADMIN only)."""
    asset_service.delete_asset(asset_id)
    return api_success(
        data={"deleted_asset_id": asset_id},
        message="Asset deleted successfully.",
    )
