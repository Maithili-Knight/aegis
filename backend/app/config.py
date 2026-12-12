import os
from datetime import timedelta
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]


class BaseConfig:
    """Base configuration shared across all environments."""

    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-secret-key-at-least-32-bytes-long")
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "dev-only-jwt-secret-key-at-least-32-bytes-long")
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(
        minutes=int(os.getenv("JWT_ACCESS_TOKEN_EXPIRES_MINUTES", "60"))
    )

    SQLALCHEMY_TRACK_MODIFICATIONS = False
    CORS_ORIGINS = [
        origin.strip()
        for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
        if origin.strip()
    ]

    ML_MODELS_DIR = os.getenv("AEGIS_ML_MODELS_DIR", str(_REPO_ROOT / "ml" / "models"))
    ML_MODEL_VERSION = os.getenv("AEGIS_ML_MODEL_VERSION") or None
    PREDICTION_MAX_STALENESS_SECONDS = int(
        os.getenv("PREDICTION_MAX_STALENESS_SECONDS", "3600")
    )


class DevelopmentConfig(BaseConfig):
    """Local development configuration."""

    DEBUG = True
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL",
        "sqlite:///aegis_dev.db",
    )


class TestingConfig(BaseConfig):
    """Pytest configuration using isolated in-memory SQLite."""

    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=15)


class ProductionConfig(BaseConfig):
    """Production configuration requiring explicit secrets and database URI."""

    DEBUG = False
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL")

    @classmethod
    def validate(cls) -> None:
        required = ("SECRET_KEY", "JWT_SECRET_KEY", "DATABASE_URL")
        missing = [key for key in required if not os.getenv(key)]
        if missing:
            raise RuntimeError(
                f"Missing required production environment variables: {', '.join(missing)}"
            )


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
