from app.models import User


def test_public_register_defaults_to_technician_and_hashes_password(app, client):
    resp = client.post(
        "/api/auth/register",
        json={
            "name": "Elena Vance",
            "email": "elena@aegis.local",
            "password": "StrongPassword!1",
        },
    )
    assert resp.status_code == 201
    data = resp.get_json()["data"]["user"]
    assert data["email"] == "elena@aegis.local"
    assert data["role"] == "TECHNICIAN"
    assert "password_hash" not in data

    user = User.query.filter_by(email="elena@aegis.local").first()
    assert user is not None
    assert user.password_hash != "StrongPassword!1"
    assert user.check_password("StrongPassword!1")


def test_public_register_blocks_admin_privilege_escalation(client):
    resp = client.post(
        "/api/auth/register",
        json={
            "name": "Evil Actor",
            "email": "evil@aegis.local",
            "password": "StrongPassword!1",
            "role": "ADMIN",
        },
    )
    assert resp.status_code == 403
    assert resp.get_json()["error"]["code"] == "FORBIDDEN"


def test_admin_can_provision_manager_account(client, admin_headers):
    resp = client.post(
        "/api/auth/register",
        headers=admin_headers,
        json={
            "name": "Ops Manager",
            "email": "ops@aegis.local",
            "password": "StrongPassword!1",
            "role": "MAINTENANCE_MANAGER",
        },
    )
    assert resp.status_code == 201
    assert resp.get_json()["data"]["user"]["role"] == "MAINTENANCE_MANAGER"


def test_duplicate_email_rejected(client):
    payload = {"name": "Tech One", "email": "dup@aegis.local", "password": "StrongPassword!1"}
    assert client.post("/api/auth/register", json=payload).status_code == 201
    dup = client.post("/api/auth/register", json=payload)
    assert dup.status_code == 409
    assert dup.get_json()["error"]["code"] == "EMAIL_EXISTS"


def test_login_and_me_endpoint(client):
    client.post(
        "/api/auth/register",
        json={"name": "Tech Two", "email": "tech2@aegis.local", "password": "StrongPassword!1"},
    )
    bad = client.post(
        "/api/auth/login", json={"email": "tech2@aegis.local", "password": "WrongPassword"}
    )
    assert bad.status_code == 401

    login_resp = client.post(
        "/api/auth/login", json={"email": "tech2@aegis.local", "password": "StrongPassword!1"}
    )
    assert login_resp.status_code == 200
    token = login_resp.get_json()["data"]["access_token"]

    me_resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    assert me_resp.get_json()["data"]["user"]["email"] == "tech2@aegis.local"


def test_protected_endpoint_requires_valid_token(client):
    missing = client.get("/api/auth/me")
    assert missing.status_code == 401
    assert missing.get_json()["error"]["code"] == "UNAUTHORIZED"

    invalid = client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert invalid.status_code == 401
    assert invalid.get_json()["error"]["code"] == "INVALID_TOKEN"


def test_users_listing_rbac(client, admin_headers, manager_headers, technician_headers):
    assert client.get("/api/users", headers=admin_headers).status_code == 200
    mgr_resp = client.get("/api/users?role=TECHNICIAN", headers=manager_headers)
    assert mgr_resp.status_code == 200
    assert all(u["role"] == "TECHNICIAN" for u in mgr_resp.get_json()["data"]["users"])

    tech_resp = client.get("/api/users", headers=technician_headers)
    assert tech_resp.status_code == 403
    assert tech_resp.get_json()["error"]["code"] == "FORBIDDEN"
