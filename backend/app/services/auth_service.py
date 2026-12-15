from datetime import timedelta
from typing import Any, Optional

from flask import current_app
from flask_jwt_extended import create_access_token

from app.extensions import db
from app.models.user import VALID_ROLES, User
from app.utils.errors import APIError


def register_user(data: dict[str, Any], acting_user: Optional[User] = None) -> User:
    """Validate input, enforce role-assignment rules, and create a new user."""
    if not isinstance(data, dict):
        raise APIError("Request body must be a JSON object.", 400, "VALIDATION_ERROR")

    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    requested_role = (data.get("role") or "TECHNICIAN").strip().upper()

    errors: dict[str, str] = {}
    if len(name) < 2:
        errors["name"] = "Name must be at least 2 characters."
    if not email or "@" not in email or "." not in email.split("@")[-1]:
        errors["email"] = "A valid email address is required."
    if not isinstance(password, str) or len(password) < 8:
        errors["password"] = "Password must be at least 8 characters."
    if requested_role not in VALID_ROLES:
        errors["role"] = f"Role must be one of: {', '.join(VALID_ROLES)}."

    if errors:
        raise APIError("Invalid registration data.", 400, "VALIDATION_ERROR", details=errors)

    # Prevent privilege escalation on public registration.
    if requested_role != "TECHNICIAN" and (acting_user is None or acting_user.role != "ADMIN"):
        raise APIError(
            "Only ADMIN users may provision ADMIN or MAINTENANCE_MANAGER accounts.",
            403,
            "FORBIDDEN",
        )

    if User.query.filter_by(email=email).first() is not None:
        raise APIError("A user with this email already exists.", 409, "EMAIL_EXISTS")

    user = User(name=name, email=email, role=requested_role)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user


def authenticate_user(data: dict[str, Any]) -> dict[str, Any]:
    """Verify credentials, enforce optional role selection match, and issue a signed JWT."""
    if not isinstance(data, dict):
        raise APIError("Request body must be a JSON object.", 400, "VALIDATION_ERROR")

    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    raw_expected_role = data.get("expected_role")
    remember_me = data.get("remember_me", False)

    if not email or not password:
        raise APIError("Email and password are required.", 400, "VALIDATION_ERROR")

    if not isinstance(remember_me, bool):
        raise APIError("remember_me must be a boolean.", 400, "VALIDATION_ERROR")

    expected_role: Optional[str] = None
    if raw_expected_role is not None and str(raw_expected_role).strip() != "":
        expected_role = str(raw_expected_role).strip().upper()
        if expected_role not in VALID_ROLES:
            raise APIError(
                f"Invalid selected role. Must be one of: {', '.join(VALID_ROLES)}.",
                400,
                "VALIDATION_ERROR",
            )

    user = User.query.filter_by(email=email).first()
    if user is None or not user.check_password(password):
        raise APIError("Invalid email or password.", 401, "INVALID_CREDENTIALS")

    if expected_role is not None and user.role != expected_role:
        raise APIError(
            "Authentication rejected: the selected role does not match your assigned account role.",
            403,
            "ROLE_MISMATCH",
        )

    default_expiry: timedelta = current_app.config["JWT_ACCESS_TOKEN_EXPIRES"]
    expires_delta = timedelta(days=7) if remember_me else default_expiry

    access_token = create_access_token(
        identity=str(user.id),
        additional_claims={"role": user.role, "email": user.email},
        expires_delta=expires_delta,
    )
    return {
        "access_token": access_token,
        "token_type": "Bearer",
        "expires_in_seconds": int(expires_delta.total_seconds()),
        "remember_me": remember_me,
        "user": user.to_dict(),
    }


def list_users(role_filter: Optional[str] = None) -> list[User]:
    """List registered users, optionally filtered by role."""
    query = User.query
    if role_filter:
        normalized = role_filter.strip().upper()
        if normalized not in VALID_ROLES:
            raise APIError(
                f"Invalid role filter. Must be one of: {', '.join(VALID_ROLES)}.",
                400,
                "VALIDATION_ERROR",
            )
        query = query.filter_by(role=normalized)
    return query.order_by(User.id.asc()).all()
