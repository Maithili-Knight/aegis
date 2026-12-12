from flask import Blueprint, current_app
from sqlalchemy import text

from app.extensions import db
from app.utils.responses import api_error, api_success

health_bp = Blueprint("health", __name__, url_prefix="/api/health")


@health_bp.get("")
def health_check():
    """Verify API availability and database connectivity."""
    try:
        db.session.execute(text("SELECT 1"))
        db_status = "connected"
    except Exception as exc:
        current_app.logger.exception("Database health check failed: %s", exc)
        return api_error(
            message="Service degraded: database unreachable",
            status_code=503,
            error_code="DATABASE_UNAVAILABLE",
        )

    return api_success(
        data={
            "service": "aegis-api",
            "database": db_status,
            "environment": current_app.config.get("ENV_NAME", "development"),
        },
        message="AEGIS API is healthy",
        status_code=200,
    )
