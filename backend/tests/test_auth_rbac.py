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


def test_role_matched_login_succeeds_for_all_roles(app, client):
    from flask_jwt_extended import decode_token
    from app.extensions import db

    accounts = [
        ("Admin User", "radmin@aegis.local", "StrongPassword!1", "ADMIN"),
        ("Manager User", "rmgr@aegis.local", "StrongPassword!1", "MAINTENANCE_MANAGER"),
        ("Tech User", "rtech@aegis.local", "StrongPassword!1", "TECHNICIAN"),
    ]
    for name, email, pw, role in accounts:
        u = User(name=name, email=email, role=role)
        u.set_password(pw)
        db.session.add(u)
    db.session.commit()

    for _name, email, pw, expected_role in accounts:
        resp = client.post(
            "/api/auth/login",
            json={"email": email, "password": pw, "expected_role": expected_role},
        )
        assert resp.status_code == 200
        data = resp.get_json()["data"]
        assert data["user"]["role"] == expected_role
        assert data["remember_me"] is False
        claims = decode_token(data["access_token"])
        assert claims["role"] == expected_role


def test_role_mismatch_rejected_without_issuing_token(app, client):
    from app.extensions import db

    tech = User(name="Tech Account", email="mismatch-tech@aegis.local", role="TECHNICIAN")
    tech.set_password("StrongPassword!1")
    mgr = User(name="Mgr Account", email="mismatch-mgr@aegis.local", role="MAINTENANCE_MANAGER")
    mgr.set_password("StrongPassword!1")
    db.session.add_all([tech, mgr])
    db.session.commit()

    # Technician tries to sign in as Admin -> 403 ROLE_MISMATCH
    resp = client.post(
        "/api/auth/login",
        json={
            "email": "mismatch-tech@aegis.local",
            "password": "StrongPassword!1",
            "expected_role": "ADMIN",
        },
    )
    assert resp.status_code == 403
    body = resp.get_json()
    assert body["error"]["code"] == "ROLE_MISMATCH"
    assert "data" not in body or body.get("data") is None

    # Manager tries to sign in as Admin -> 403 ROLE_MISMATCH
    resp2 = client.post(
        "/api/auth/login",
        json={
            "email": "mismatch-mgr@aegis.local",
            "password": "StrongPassword!1",
            "expected_role": "ADMIN",
        },
    )
    assert resp2.status_code == 403
    assert resp2.get_json()["error"]["code"] == "ROLE_MISMATCH"

    # Wrong password with mismatched role must return 401 (no role enumeration)
    resp3 = client.post(
        "/api/auth/login",
        json={
            "email": "mismatch-tech@aegis.local",
            "password": "WrongPassword!",
            "expected_role": "ADMIN",
        },
    )
    assert resp3.status_code == 401
    assert resp3.get_json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_login_validates_expected_role_and_remember_me(app, client):
    from app.extensions import db

    user = User(name="Tech Val", email="valtech@aegis.local", role="TECHNICIAN")
    user.set_password("StrongPassword!1")
    db.session.add(user)
    db.session.commit()

    bad_role = client.post(
        "/api/auth/login",
        json={
            "email": "valtech@aegis.local",
            "password": "StrongPassword!1",
            "expected_role": "SUPERUSER",
        },
    )
    assert bad_role.status_code == 400
    assert bad_role.get_json()["error"]["code"] == "VALIDATION_ERROR"

    bad_rem = client.post(
        "/api/auth/login",
        json={
            "email": "valtech@aegis.local",
            "password": "StrongPassword!1",
            "remember_me": "yes",
        },
    )
    assert bad_rem.status_code == 400

    rem = client.post(
        "/api/auth/login",
        json={
            "email": "valtech@aegis.local",
            "password": "StrongPassword!1",
            "expected_role": "TECHNICIAN",
            "remember_me": True,
        },
    )
    assert rem.status_code == 200
    rem_data = rem.get_json()["data"]
    assert rem_data["remember_me"] is True
    assert rem_data["expires_in_seconds"] == 7 * 86400


def test_expired_token_and_unauthorized_role_endpoints_rejected(
    app, client, sample_asset, technician_headers, manager_headers
):
    from datetime import timedelta
    from flask_jwt_extended import create_access_token
    from app.extensions import db

    user = User.query.filter_by(email="tech@test.local").first()
    with app.app_context():
        expired_token = create_access_token(
            identity=str(user.id),
            additional_claims={"role": user.role, "email": user.email},
            expires_delta=timedelta(seconds=-5),
        )
        # Even if a token claims ADMIN, @role_required checks authoritative DB role
        spoofed_claim_token = create_access_token(
            identity=str(user.id),
            additional_claims={"role": "ADMIN", "email": user.email},
        )

    expired_headers = {"Authorization": f"Bearer {expired_token}"}
    for path in ("/api/auth/me", "/api/assets", "/api/work-orders"):
        r = client.get(path, headers=expired_headers)
        assert r.status_code == 401
        assert r.get_json()["error"]["code"] == "TOKEN_EXPIRED"

    # Spoofed JWT role claim must still be denied because DB role is TECHNICIAN
    spoof_headers = {"Authorization": f"Bearer {spoofed_claim_token}"}
    assert client.get("/api/thresholds", headers=spoof_headers).status_code == 403
    assert client.get("/api/users", headers=spoof_headers).status_code == 403
    assert client.post(f"/api/predictions/run/{sample_asset.id}", headers=technician_headers).status_code == 403
    assert client.get("/api/thresholds", headers=manager_headers).status_code == 403
    db.session.rollback()
