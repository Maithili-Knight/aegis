from flask import Blueprint, g, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db
from app.models.user import User
from app.services import auth_service
from app.utils.decorators import role_required
from app.utils.errors import APIError
from app.utils.responses import api_success

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _get_json_body() -> dict:
    payload = request.get_json(silent=True)
    if payload is None:
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")
    return payload


@auth_bp.post("/register")
@jwt_required(optional=True)
def register():
    """Register a new user account."""
    acting_user = None
    identity = get_jwt_identity()
    if identity is not None:
        try:
            acting_user = db.session.get(User, int(identity))
        except (TypeError, ValueError):
            acting_user = None

    user = auth_service.register_user(_get_json_body(), acting_user=acting_user)
    return api_success(
        data={"user": user.to_dict()},
        message="User registered successfully.",
        status_code=201,
    )


@auth_bp.post("/login")
def login():
    """Authenticate credentials and return a JWT access token."""
    result = auth_service.authenticate_user(_get_json_body())
    return api_success(data=result, message="Authentication successful.", status_code=200)


@auth_bp.get("/me")
@role_required()
def me():
    """Return the authenticated user's profile."""
    return api_success(
        data={"user": g.current_user.to_dict()},
        message="Current user retrieved.",
        status_code=200,
    )
