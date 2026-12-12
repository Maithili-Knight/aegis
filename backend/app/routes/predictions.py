from flask import Blueprint, request

from app.services import prediction_service
from app.utils.decorators import role_required
from app.utils.errors import APIError
from app.utils.responses import api_success

predictions_bp = Blueprint("predictions", __name__, url_prefix="/api/predictions")


@predictions_bp.post("/run/<int:asset_id>")
@role_required("ADMIN", "MAINTENANCE_MANAGER")
def run_prediction(asset_id: int):
    """Execute ML health prediction, SHAP explanation, and anomaly check for an asset."""
    options = None
    if request.data and request.data.strip():
        options = request.get_json(silent=True)
        if options is None:
            raise APIError("Invalid JSON request body.", 400, "INVALID_JSON")

    result = prediction_service.run_prediction_for_asset(asset_id=asset_id, options=options)
    return api_success(
        data=result,
        message="Prediction generated and persisted successfully.",
        status_code=201,
    )


@predictions_bp.get("/<int:asset_id>")
@role_required("ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN")
def get_predictions(asset_id: int):
    """Retrieve prediction history for an asset."""
    raw_limit = request.args.get("limit", "50")
    try:
        limit = int(raw_limit)
    except ValueError as exc:
        raise APIError("limit query parameter must be an integer.", 400, "VALIDATION_ERROR") from exc

    preds = prediction_service.list_predictions_for_asset(asset_id=asset_id, limit=limit)
    return api_success(
        data={"predictions": [p.to_dict(include_explanation=True) for p in preds]},
        message="Prediction history retrieved successfully.",
        meta={"asset_id": asset_id, "count": len(preds)},
    )


@predictions_bp.get("/<int:asset_id>/latest")
@role_required("ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN")
def get_latest_prediction(asset_id: int):
    """Retrieve the most recent prediction for an asset."""
    pred = prediction_service.get_latest_prediction_or_404(asset_id=asset_id)
    return api_success(
        data={"prediction": pred.to_dict(include_explanation=True)},
        message="Latest prediction retrieved successfully.",
    )


@predictions_bp.get("/<int:asset_id>/explanation")
@role_required("ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN")
def get_latest_explanation(asset_id: int):
    """Retrieve SHAP explanation details for an asset's latest prediction."""
    pred = prediction_service.get_latest_prediction_or_404(asset_id=asset_id)
    return api_success(
        data={"explanation": pred.to_explanation_dict()},
        message="Latest prediction explanation retrieved successfully.",
    )
