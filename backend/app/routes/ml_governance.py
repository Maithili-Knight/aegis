from flask import Blueprint, g, request

from app.services import ml_governance_service
from app.utils.decorators import role_required
from app.utils.errors import APIError
from app.utils.responses import api_success

ml_bp = Blueprint("ml", __name__, url_prefix="/api/ml")


def _get_json_body(required: bool = True) -> dict:
    payload = request.get_json(silent=True)
    if payload is None:
        if not required:
            return {}
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")
    return payload


@ml_bp.get("/overview")
@role_required("ADMIN", "MAINTENANCE_MANAGER")
def overview():
    """Return active model, version registry, training runs, and candidate readiness."""
    data = ml_governance_service.get_ml_governance_overview()
    return api_success(data=data, message="ML governance overview retrieved.")


@ml_bp.get("/outcomes")
@role_required("ADMIN", "MAINTENANCE_MANAGER")
def list_outcomes():
    """List verified maintenance outcomes and unverified completed work orders."""
    data = ml_governance_service.list_outcomes_and_pending()
    return api_success(data=data, message="Maintenance outcomes retrieved.")


@ml_bp.post("/outcomes")
@role_required("ADMIN", "MAINTENANCE_MANAGER")
def create_outcome():
    """Explicitly verify a COMPLETED work order outcome for potential ML retraining."""
    outcome = ml_governance_service.verify_work_order_outcome(
        payload=_get_json_body(required=True),
        current_user=g.current_user,
    )
    return api_success(
        data={"outcome": outcome.to_dict(include_features=False)},
        message="Maintenance outcome verified and recorded.",
        status_code=201,
    )


@ml_bp.post("/retrain")
@role_required("ADMIN", "MAINTENANCE_MANAGER")
def retrain():
    """Evaluate verified candidates and execute controlled retraining when ready."""
    result = ml_governance_service.trigger_controlled_retraining(
        payload=_get_json_body(required=False),
        current_user=g.current_user,
    )
    return api_success(data=result, message=result["message"], status_code=200)


@ml_bp.post("/models/<string:version>/approve")
@role_required("ADMIN")
def approve_model(version: str):
    """Approve and promote a validated candidate model version (ADMIN only)."""
    body = _get_json_body(required=False)
    notes = body.get("notes", "") if isinstance(body, dict) else ""
    result = ml_governance_service.approve_candidate_model(
        version=version,
        notes=notes,
        current_user=g.current_user,
    )
    return api_success(data=result, message=f"Model {version} promoted to active production.")


@ml_bp.post("/models/<string:version>/reject")
@role_required("ADMIN")
def reject_model(version: str):
    """Reject a candidate model version (ADMIN only)."""
    body = _get_json_body(required=False)
    notes = body.get("notes", "") if isinstance(body, dict) else ""
    result = ml_governance_service.reject_candidate_model(
        version=version,
        notes=notes,
        current_user=g.current_user,
    )
    return api_success(data=result, message=f"Model {version} rejected.")


@ml_bp.post("/models/<string:version>/rollback")
@role_required("ADMIN")
def rollback_model(version: str):
    """Roll back the active production model to an earlier verified version (ADMIN only)."""
    body = _get_json_body(required=False)
    notes = body.get("notes", "") if isinstance(body, dict) else ""
    result = ml_governance_service.rollback_to_model_version(
        version=version,
        notes=notes,
        current_user=g.current_user,
    )
    return api_success(data=result, message=f"Active model rolled back to {version}.")
