from flask import Blueprint, request

from app.services import auth_service
from app.utils.decorators import role_required
from app.utils.responses import api_success

users_bp = Blueprint("users", __name__, url_prefix="/api/users")


@users_bp.get("")
@role_required("ADMIN", "MAINTENANCE_MANAGER")
def get_users():
    """List platform users (restricted to ADMIN and MAINTENANCE_MANAGER)."""
    role_filter = request.args.get("role")
    users = auth_service.list_users(role_filter=role_filter)
    return api_success(
        data={"users": [u.to_dict() for u in users]},
        message="Users retrieved successfully.",
        meta={"count": len(users)},
    )
