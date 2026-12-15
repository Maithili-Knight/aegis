from flask import Flask

from app.routes.alerts import alerts_bp
from app.routes.assets import assets_bp
from app.routes.auth import auth_bp
from app.routes.docs import docs_bp
from app.routes.health import health_bp
from app.routes.ml_governance import ml_bp
from app.routes.predictions import predictions_bp
from app.routes.sensors import sensors_bp
from app.routes.thresholds import thresholds_bp
from app.routes.users import users_bp
from app.routes.work_orders import work_orders_bp


def register_blueprints(app: Flask) -> None:
    """Register all API route blueprints."""
    app.register_blueprint(health_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(users_bp)
    app.register_blueprint(assets_bp)
    app.register_blueprint(sensors_bp)
    app.register_blueprint(predictions_bp)
    app.register_blueprint(alerts_bp)
    app.register_blueprint(work_orders_bp)
    app.register_blueprint(thresholds_bp)
    app.register_blueprint(ml_bp)
    app.register_blueprint(docs_bp)
