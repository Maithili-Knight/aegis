from flask import Blueprint, request

from app.services import sensor_service
from app.utils.decorators import role_required
from app.utils.errors import APIError
from app.utils.responses import api_success

sensors_bp = Blueprint("sensors", __name__, url_prefix="/api/sensors")


@sensors_bp.post("/ingest")
@role_required("ADMIN")
def ingest_readings():
    """Ingest single or batch sensor readings with physical & idempotency validation."""
    payload = request.get_json(silent=True)
    if payload is None:
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")

    idempotency_key = request.headers.get("Idempotency-Key")
    result = sensor_service.ingest_sensor_data(payload, idempotency_header=idempotency_key)
    return api_success(
        data=result,
        message="Sensor data ingested successfully.",
        status_code=201,
    )


@sensors_bp.get("/<int:asset_id>")
@role_required("ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN")
def get_asset_sensors(asset_id: int):
    """Retrieve historical sensor readings for an asset."""
    sensor_type = request.args.get("sensor_type")
    raw_limit = request.args.get("limit", "100")
    try:
        limit = int(raw_limit)
    except ValueError as exc:
        raise APIError("limit query parameter must be an integer.", 400, "VALIDATION_ERROR") from exc

    readings = sensor_service.get_asset_readings(
        asset_id=asset_id,
        sensor_type=sensor_type,
        limit=limit,
    )
    return api_success(
        data={"readings": [r.to_dict() for r in readings]},
        message="Sensor readings retrieved successfully.",
        meta={"asset_id": asset_id, "count": len(readings)},
    )


@sensors_bp.get("/<int:asset_id>/latest")
@role_required("ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN")
def get_latest_asset_sensors(asset_id: int):
    """Retrieve the latest reading per sensor type for an asset."""
    readings = sensor_service.get_latest_asset_readings(asset_id=asset_id)
    return api_success(
        data={"readings": [r.to_dict() for r in readings]},
        message="Latest sensor readings retrieved successfully.",
        meta={"asset_id": asset_id, "count": len(readings)},
    )
