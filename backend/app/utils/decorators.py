from functools import wraps
from typing import Callable

from flask import g
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db
from app.models.user import User
from app.utils.errors import APIError


def role_required(*allowed_roles: str) -> Callable:
    """Enforce JWT authentication and server-side role membership."""

    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        @jwt_required()
        def wrapper(*args, **kwargs):
            identity = get_jwt_identity()
            try:
                user_id = int(identity)
            except (TypeError, ValueError) as exc:
                raise APIError(
                    message="Invalid authentication identity.",
                    status_code=401,
                    error_code="UNAUTHORIZED",
                ) from exc

            user = db.session.get(User, user_id)
            if user is None:
                raise APIError(
                    message="Authenticated user no longer exists.",
                    status_code=401,
                    error_code="UNAUTHORIZED",
                )

            if allowed_roles and user.role not in allowed_roles:
                raise APIError(
                    message="You do not have permission to perform this action.",
                    status_code=403,
                    error_code="FORBIDDEN",
                    details={"required_roles": list(allowed_roles), "user_role": user.role},
                )

            g.current_user = user
            return fn(*args, **kwargs)

        return wrapper

    return decorator
