import io
from contextlib import redirect_stdout
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from flask import Flask
from flask_migrate import Migrate

from app.config import ProductionConfig
from app.extensions import db


def _set_valid_prod_env(monkeypatch):
    monkeypatch.setenv(
        "SECRET_KEY",
        "9f8e7d6c5b4a392817263544536271809f8e7d6c5b4a39281726354453627180",
    )
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f809",
    )
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://aegis_user:strongpass123@db:5432/aegis_db",
    )


def test_production_config_rejects_missing_placeholder_and_weak_secrets(monkeypatch):
    _set_valid_prod_env(monkeypatch)
    ProductionConfig.validate()

    # Missing variable
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="Missing required production"):
        ProductionConfig.validate()

    # Short / weak JWT key
    _set_valid_prod_env(monkeypatch)
    monkeypatch.setenv("JWT_SECRET_KEY", "short-weak-key")
    with pytest.raises(RuntimeError, match="at least 32 characters"):
        ProductionConfig.validate()

    # Placeholder pattern rejected
    _set_valid_prod_env(monkeypatch)
    monkeypatch.setenv(
        "SECRET_KEY",
        "replace-with-64-char-random-hex-from-secrets-token-hex",
    )
    with pytest.raises(RuntimeError, match="placeholder"):
        ProductionConfig.validate()

    _set_valid_prod_env(monkeypatch)
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "dev-only-jwt-secret-key-at-least-32-bytes-long",
    )
    with pytest.raises(RuntimeError, match="placeholder"):
        ProductionConfig.validate()

    # Identical SECRET_KEY and JWT_SECRET_KEY rejected
    _set_valid_prod_env(monkeypatch)
    same = "9f8e7d6c5b4a392817263544536271809f8e7d6c5b4a39281726354453627180"
    monkeypatch.setenv("SECRET_KEY", same)
    monkeypatch.setenv("JWT_SECRET_KEY", same)
    with pytest.raises(RuntimeError, match="distinct"):
        ProductionConfig.validate()

    # SQLite rejected in production
    _set_valid_prod_env(monkeypatch)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///aegis_dev.db")
    with pytest.raises(RuntimeError, match="PostgreSQL"):
        ProductionConfig.validate()


def test_alembic_migrations_compile_cleanly_for_postgresql_dialect():
    backend_dir = Path(__file__).resolve().parents[1]
    migrations_dir = backend_dir / "migrations"
    alembic_ini = migrations_dir / "alembic.ini"

    temp_app = Flask("pg_sql_check")
    temp_app.config["SQLALCHEMY_DATABASE_URI"] = (
        "postgresql+psycopg://aegis:check@localhost:5432/aegis_db"
    )
    temp_app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    db.init_app(temp_app)
    Migrate(temp_app, db)

    with temp_app.app_context():
        cfg = AlembicConfig(str(alembic_ini))
        cfg.set_main_option("script_location", str(migrations_dir))
        cfg.set_main_option(
            "sqlalchemy.url",
            "postgresql+psycopg://aegis:check@localhost:5432/aegis_db",
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            command.upgrade(cfg, "head", sql=True)
        sql_script = buf.getvalue()

    assert "CREATE TABLE sensor_thresholds" in sql_script
    assert "CREATE TABLE sensor_threshold_audits" in sql_script
    assert "CREATE TABLE work_orders" in sql_script
    assert "CREATE TABLE maintenance_logs" in sql_script
    assert "DEFAULT true" in sql_script
    assert "DEFAULT false" in sql_script
