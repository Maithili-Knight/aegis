from app.cli import seed_database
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
