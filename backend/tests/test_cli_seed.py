import pytest

from app.cli import seed_database, sync_seed_passwords
from app.models import Alert, Asset, MaintenanceLog, SensorReading, User, WorkOrder


def test_seed_database_is_idempotent(app):
    first = seed_database()
    assert first["users"] == 3
    assert first["assets"] == 3
    assert first["sensor_readings"] == 12
    assert first["alerts"] == 1
    assert first["work_orders"] == 1
    assert first["maintenance_logs"] == 1

    second = seed_database()
    assert all(count == 0 for count in second.values())
    assert User.query.count() == 3
    assert Asset.query.count() == 3
    assert SensorReading.query.count() == 12
    assert Alert.query.count() == 1
    assert WorkOrder.query.count() == 1
    assert MaintenanceLog.query.count() == 1


def test_sync_seed_passwords_updates_existing_users(app, monkeypatch):
    seed_database()

    monkeypatch.setenv("SEED_ADMIN_PASSWORD", "NewStrongAdminPass#2026")
    monkeypatch.setenv("SEED_MANAGER_PASSWORD", "NewStrongMgrPass#2026")
    monkeypatch.setenv("SEED_TECHNICIAN_PASSWORD", "NewStrongTechPass#2026")

    updated = sync_seed_passwords()
    assert updated == 3

    admin = User.query.filter_by(email="admin@aegis.local").first()
    manager = User.query.filter_by(email="manager@aegis.local").first()
    assert admin is not None and admin.check_password("NewStrongAdminPass#2026")
    assert manager is not None and manager.check_password("NewStrongMgrPass#2026")


def test_seed_password_enforces_production_length_rule(app, monkeypatch):
    monkeypatch.setitem(app.config, "ENV_NAME", "production")
    monkeypatch.setenv("SEED_ADMIN_PASSWORD", "short9chr")
    with pytest.raises(RuntimeError, match="at least 12 characters"):
        sync_seed_passwords()
