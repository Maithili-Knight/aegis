import os
from datetime import timedelta
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]

WEAK_SECRET_PATTERNS = (
    "change-me",
    "dev-only",
    "placeholder",
    "changeme",
    "replace-me",
    "replace-with",
    "default-secret",
    "secret-key",
    "aegisdev",
    "123456",
    "password",
)


def _validate_strong_secret(name: str, value: str) -> None:
    if len(value.strip()) < 32:
        raise RuntimeError(
            f"Production {name} must be at least 32 characters long."
        )
    lowered = value.strip().lower()
    if any(pattern in lowered for pattern in WEAK_SECRET_PATTERNS):
        raise RuntimeError(
            f"Production {name} cannot use a placeholder or default secret value."
        )
    if len(set(value.strip())) < 8:
        raise RuntimeError(
            f"Production {name} has insufficient character entropy."
        )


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
    """Production configuration requiring explicit strong secrets and PostgreSQL URI."""

    DEBUG = False
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL")
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
    }

    @classmethod
    def validate(cls) -> None:
        required = ("SECRET_KEY", "JWT_SECRET_KEY", "DATABASE_URL")
        missing = [key for key in required if not (os.getenv(key) or "").strip()]
        if missing:
            raise RuntimeError(
                f"Missing required production environment variables: {', '.join(missing)}"
            )

        secret_key = os.getenv("SECRET_KEY", "")
        jwt_secret = os.getenv("JWT_SECRET_KEY", "")
        db_url = os.getenv("DATABASE_URL", "").strip()

        _validate_strong_secret("SECRET_KEY", secret_key)
        _validate_strong_secret("JWT_SECRET_KEY", jwt_secret)

        if secret_key == jwt_secret:
            raise RuntimeError(
                "Production SECRET_KEY and JWT_SECRET_KEY must be distinct."
            )

        if db_url.lower().startswith("sqlite"):
            raise RuntimeError(
                "Production DATABASE_URL cannot use SQLite; configure PostgreSQL."
            )
        if not db_url.lower().startswith(("postgresql://", "postgresql+psycopg://", "postgresql+psycopg2://")):
            raise RuntimeError(
                "Production DATABASE_URL must target PostgreSQL."
            )


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
