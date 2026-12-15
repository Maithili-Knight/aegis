import os
from typing import Optional

from dotenv import load_dotenv
from flask import Flask
from sqlalchemy import event
from sqlalchemy.engine import Engine
from werkzeug.exceptions import HTTPException

from app.cli import register_cli_commands
from app.config import CONFIG_MAP, ProductionConfig
from app.extensions import cors, db, jwt, migrate, sock
from app.routes import register_blueprints
from app.utils.errors import APIError
from app.utils.responses import api_error


def create_app(config_name: Optional[str] = None) -> Flask:
    """Application factory for the AEGIS modular monolith."""
    load_dotenv()

    env_name = config_name or os.getenv("FLASK_ENV", "development")
    config_cls = CONFIG_MAP.get(env_name)
    if config_cls is None:
        raise ValueError(f"Unknown configuration name: {env_name}")

    if config_cls is ProductionConfig:
        ProductionConfig.validate()

    flask_app = Flask(__name__)
    flask_app.config.from_object(config_cls)
    flask_app.config["ENV_NAME"] = env_name

    # Import models so SQLAlchemy metadata and Flask-Migrate register all tables.
    import app.models  # noqa: F401

    _init_extensions(flask_app)
    _register_sqlite_fk_pragma()
    _register_jwt_handlers()
    register_blueprints(flask_app)
    _register_error_handlers(flask_app)
    register_cli_commands(flask_app)

    return flask_app


def _init_extensions(app: Flask) -> None:
    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    cors.init_app(
        app,
        resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}},
        supports_credentials=True,
    )
    from app.routes import realtime as _realtime_routes  # noqa: F401

    sock.init_app(app)


def _register_sqlite_fk_pragma() -> None:
    @event.listens_for(Engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        # Enforce ON DELETE CASCADE and FK checks in SQLite during local dev/tests.
        module_name = type(dbapi_connection).__module__
        if module_name.startswith("sqlite3"):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()


def _register_jwt_handlers() -> None:
    @jwt.unauthorized_loader
    def handle_missing_token(reason: str):
        return api_error(
            message="Authentication token is required.",
            status_code=401,
            error_code="UNAUTHORIZED",
            details=reason,
        )

    @jwt.invalid_token_loader
    def handle_invalid_token(reason: str):
        return api_error(
            message="Invalid authentication token.",
            status_code=401,
            error_code="INVALID_TOKEN",
            details=reason,
        )

    @jwt.expired_token_loader
    def handle_expired_token(_jwt_header, _jwt_payload):
        return api_error(
            message="Authentication token has expired.",
            status_code=401,
            error_code="TOKEN_EXPIRED",
        )


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(APIError)
    def handle_api_error(err: APIError):
        return api_error(
            message=err.message,
            status_code=err.status_code,
            error_code=err.error_code,
            details=err.details,
        )

    @app.errorhandler(HTTPException)
    def handle_http_exception(err: HTTPException):
        return api_error(
            message=err.description or "HTTP error",
            status_code=err.code or 500,
            error_code=err.name.upper().replace(" ", "_"),
        )

    @app.errorhandler(Exception)
    def handle_unexpected_error(err: Exception):
        app.logger.exception("Unhandled exception: %s", err)
        return api_error(
            message="An unexpected internal server error occurred.",
            status_code=500,
            error_code="INTERNAL_SERVER_ERROR",
        )
