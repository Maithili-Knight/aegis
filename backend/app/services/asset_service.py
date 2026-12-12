from datetime import date
from typing import Any, Optional

from app.extensions import db
from app.models.asset import VALID_ASSET_STATUSES, VALID_CRITICALITIES, Asset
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
