import pytest

from app import create_app
from app.extensions import db
from app.models import Asset, User
from app.services.threshold_service import seed_demo_thresholds


@pytest.fixture()
def app():
    """Create a Flask application configured for testing."""
    application = create_app("testing")
    with application.app_context():
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    """Provide a Flask test client."""
    return app.test_client()


def _create_user_and_headers(client, name: str, email: str, password: str, role: str) -> dict[str, str]:
    user = User(name=name, email=email, role=role)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()

    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    token = resp.get_json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def admin_headers(app, client):
    return _create_user_and_headers(client, "Admin User", "admin@test.local", "Password123!", "ADMIN")


@pytest.fixture()
def manager_headers(app, client):
    return _create_user_and_headers(
        client, "Manager User", "manager@test.local", "Password123!", "MAINTENANCE_MANAGER"
    )


@pytest.fixture()
def technician_headers(app, client):
    return _create_user_and_headers(
        client, "Tech User", "tech@test.local", "Password123!", "TECHNICIAN"
    )


@pytest.fixture()
def sample_asset(app):
    asset = Asset(
        asset_code="PUMP-TEST-001",
        name="Test Hydraulic Pump",
        asset_type="HYDRAULIC_PUMP",
        location="Bay 1",
        manufacturer="Bosch Rexroth",
        model="A10VSO",
        criticality="HIGH",
        status="OPERATIONAL",
    )
    db.session.add(asset)
    db.session.commit()
    seed_demo_thresholds(asset_type=asset.asset_type, actor_user_id=None)
    return asset
