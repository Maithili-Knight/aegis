from pathlib import Path
import json
import threading
import time
from datetime import timedelta

import pytest
from flask_jwt_extended import create_access_token
from simple_websocket import Client as WSClient
from werkzeug.serving import make_server

from app import create_app
from app.extensions import db
from app.models import Asset, User
from app.services.realtime_service import realtime_hub
from app.services.threshold_service import seed_demo_thresholds
from app.utils.datetime_utils import utc_now


@pytest.fixture()
def live_ws_server(tmp_path):
    """Run a real threaded HTTP + WebSocket server backed by an isolated SQLite DB."""
    db_file = tmp_path / "ws_test.db"
    models_dir = str(Path(__file__).resolve().parents[2] / "ml" / "models")

    app = create_app("testing")
    app.config.update(
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{db_file.as_posix()}",
        JWT_ACCESS_TOKEN_EXPIRES=timedelta(minutes=30),
        ML_MODELS_DIR=models_dir,
        ML_MODEL_VERSION="v1.0.0",
    )

    with app.app_context():
        db.create_all()

        admin = User(name="WS Admin", email="wsadmin@test.local", role="ADMIN")
        admin.set_password("StrongPassword!1")
        mgr = User(name="WS Manager", email="wsmgr@test.local", role="MAINTENANCE_MANAGER")
        mgr.set_password("StrongPassword!1")
        tech1 = User(name="Tech One", email="wstech1@test.local", role="TECHNICIAN")
        tech1.set_password("StrongPassword!1")
        tech2 = User(name="Tech Two", email="wstech2@test.local", role="TECHNICIAN")
        tech2.set_password("StrongPassword!1")
        asset = Asset(
            asset_code="PUMP-WS-001",
            name="WebSocket Test Pump",
            asset_type="HYDRAULIC_PUMP",
            location="Bay WS",
            criticality="HIGH",
            status="OPERATIONAL",
        )
        db.session.add_all([admin, mgr, tech1, tech2, asset])
        db.session.commit()
        seed_demo_thresholds(asset_type="HYDRAULIC_PUMP", actor_user_id=admin.id)

        expired_jwt = create_access_token(
            identity=str(admin.id),
            additional_claims={"role": "ADMIN", "email": admin.email},
            expires_delta=timedelta(seconds=-5),
        )
        ids = {
            "admin_id": admin.id,
            "mgr_id": mgr.id,
            "tech1_id": tech1.id,
            "tech2_id": tech2.id,
            "asset_id": asset.id,
            "expired_jwt": expired_jwt,
        }

    server = make_server("127.0.0.1", 0, app, threaded=True)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        yield {
            "app": app,
            "client": app.test_client(),
            "base_http": f"http://127.0.0.1:{port}",
            "base_ws": f"ws://127.0.0.1:{port}/api/ws",
            **ids,
        }
    finally:
        server.shutdown()
        server.server_close()


def _login_token(http_client, email: str) -> str:
    resp = http_client.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPassword!1"},
    )
    assert resp.status_code == 200
    return resp.get_json()["data"]["access_token"]


def _recv_until(ws: WSClient, event_type: str, timeout: float = 4.0) -> dict:
    deadline = time.time() + timeout
    seen: list[dict] = []
    while time.time() < deadline:
        remaining = max(0.1, deadline - time.time())
        raw = ws.receive(timeout=remaining)
        if raw is None:
            continue
        msg = json.loads(raw)
        seen.append(msg)
        if msg.get("type") == event_type:
            return msg
    raise AssertionError(f"Did not receive WebSocket event '{event_type}'. Seen: {seen}")


def test_websocket_rejects_unauthenticated_and_expired_connections(live_ws_server):
    # No token
    ws = WSClient.connect(live_ws_server["base_ws"])
    raw = ws.receive(timeout=2)
    assert raw is not None
    err = json.loads(raw)
    assert err["type"] == "error"
    assert err["code"] == "UNAUTHORIZED"

    # Expired token
    ws_exp = WSClient.connect(
        f"{live_ws_server['base_ws']}?token={live_ws_server['expired_jwt']}"
    )
    raw_exp = ws_exp.receive(timeout=2)
    assert raw_exp is not None
    err_exp = json.loads(raw_exp)
    assert err_exp["code"] == "UNAUTHORIZED"


def test_websocket_rbac_and_live_workflow_events_and_reconnect(live_ws_server):
    http_client = live_ws_server["client"]
    asset_id = live_ws_server["asset_id"]
    tech1_id = live_ws_server["tech1_id"]
    tech2_id = live_ws_server["tech2_id"]

    admin_tok = _login_token(http_client, "wsadmin@test.local")
    mgr_tok = _login_token(http_client, "wsmgr@test.local")
    tech1_tok = _login_token(http_client, "wstech1@test.local")
    tech2_tok = _login_token(http_client, "wstech2@test.local")

    # Technician requests alerts & models channels -> server strips unauthorized channels
    ws_mgr = WSClient.connect(f"{live_ws_server['base_ws']}?token={mgr_tok}")
    ws_tech1 = WSClient.connect(
        f"{live_ws_server['base_ws']}?token={tech1_tok}&channels=alerts,models,sensors,work_orders"
    )
    ws_tech2 = WSClient.connect(f"{live_ws_server['base_ws']}?token={tech2_tok}")

    try:
        mgr_hello = _recv_until(ws_mgr, "connection.established")
        assert "alerts" in mgr_hello["data"]["channels"]

        tech1_hello = _recv_until(ws_tech1, "connection.established")
        assert "alerts" not in tech1_hello["data"]["channels"]
        assert "models" not in tech1_hello["data"]["channels"]
        assert "work_orders" in tech1_hello["data"]["channels"]
        _recv_until(ws_tech2, "connection.established")

        # Ping / Pong heartbeat support
        ws_mgr.send(json.dumps({"action": "ping"}))
        pong = _recv_until(ws_mgr, "pong")
        assert pong["type"] == "pong"

        # 1. Ingest sensor breach -> Manager gets sensor.ingested & alert.created; Tech does NOT get alert.created
        now_iso = utc_now().isoformat()
        ing = http_client.post(
            "/api/sensors/ingest",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={
                "asset_id": asset_id,
                "ingestion_id": "ws-batch-1",
                "source": "simulator:anomalous",
                "readings": [
                    {"sensor_type": "PS1", "value": 162.0, "timestamp": now_iso},
                    {"sensor_type": "VS1", "value": 2.1, "timestamp": now_iso},
                    {"sensor_type": "TS1", "value": 58.0, "timestamp": now_iso},
                ],
            },
        )
        assert ing.status_code == 201

        mgr_sensor_ev = _recv_until(ws_mgr, "sensor.ingested")
        assert mgr_sensor_ev["data"]["asset_id"] == asset_id
        mgr_alert_1 = _recv_until(ws_mgr, "alert.created")
        mgr_alert_2 = _recv_until(ws_mgr, "alert.created")
        assert {mgr_alert_1["data"]["asset_id"], mgr_alert_2["data"]["asset_id"]} == {asset_id}
        alert_id = mgr_alert_1["data"]["alert_id"]

        # Duplicate 409 submission must NOT emit a WebSocket event
        dup = http_client.post(
            "/api/sensors/ingest",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={
                "asset_id": asset_id,
                "ingestion_id": "ws-batch-1",
                "source": "simulator:anomalous",
                "readings": [{"sensor_type": "PS1", "value": 162.0, "timestamp": now_iso}],
            },
        )
        assert dup.status_code == 409
        assert ws_mgr.receive(timeout=0.3) is None

        # Tech1 received sensor.ingested, NOT alert.created
        tech_sensor_ev = _recv_until(ws_tech1, "sensor.ingested")
        assert tech_sensor_ev["data"]["asset_id"] == asset_id
        assert ws_tech1.receive(timeout=0.3) is None

        # 1b. Run prediction -> emits prediction.generated (ws_mgr & ws_tech2 get it; ws_tech1 omitted 'predictions' in channels filter)
        pred_resp = http_client.post(
            f"/api/predictions/run/{asset_id}",
            headers={"Authorization": f"Bearer {mgr_tok}"},
            json={},
        )
        assert pred_resp.status_code == 201
        mgr_pred_ev = _recv_until(ws_mgr, "prediction.generated")
        assert mgr_pred_ev["data"]["asset_id"] == asset_id
        tech2_pred_ev = _recv_until(ws_tech2, "prediction.generated")
        assert tech2_pred_ev["data"]["asset_id"] == asset_id
        assert ws_tech1.receive(timeout=0.3) is None

        # 2. Alert status change -> alert.updated to Manager only
        patch_al = http_client.patch(
            f"/api/alerts/{alert_id}",
            headers={"Authorization": f"Bearer {mgr_tok}"},
            json={"status": "ACKNOWLEDGED"},
        )
        assert patch_al.status_code == 200
        al_upd_ev = _recv_until(ws_mgr, "alert.updated")
        assert al_upd_ev["data"]["status"] == "ACKNOWLEDGED"
        assert ws_tech1.receive(timeout=0.3) is None

        # 3. Work order assigned to Tech1 -> Tech1 gets event, Tech2 must NOT receive Tech1's work order
        wo_resp = http_client.post(
            "/api/work-orders",
            headers={"Authorization": f"Bearer {mgr_tok}"},
            json={
                "asset_id": asset_id,
                "alert_id": alert_id,
                "assigned_to": tech1_id,
                "priority": "HIGH",
                "status": "ASSIGNED",
                "description": "WS live repair check",
            },
        )
        assert wo_resp.status_code == 201
        wo_id = wo_resp.get_json()["data"]["work_order"]["id"]

        _recv_until(ws_mgr, "work_order.created")
        _recv_until(ws_mgr, "work_order.assigned")
        tech1_wo_ev = _recv_until(ws_tech1, "work_order.created")
        assert tech1_wo_ev["data"]["work_order_id"] == wo_id
        _recv_until(ws_tech1, "work_order.assigned")
        assert ws_tech2.receive(timeout=0.3) is None

        # 4. Tech1 starts work + appends maintenance log -> Tech1 & Manager receive; Tech2 blocked
        wo_patch = http_client.patch(
            f"/api/work-orders/{wo_id}",
            headers={"Authorization": f"Bearer {tech1_tok}"},
            json={"status": "IN_PROGRESS", "notes": "Starting WS repair"},
        )
        assert wo_patch.status_code == 200
        _recv_until(ws_mgr, "work_order.status_changed")
        _recv_until(ws_tech1, "work_order.status_changed")

        log_resp = http_client.post(
            f"/api/work-orders/{wo_id}/logs",
            headers={"Authorization": f"Bearer {tech1_tok}"},
            json={"action_type": "REPAIR_ACTION", "repair_action": "Reseated valve", "notes": "Done"},
        )
        assert log_resp.status_code == 201
        _recv_until(ws_mgr, "maintenance_log.recorded")
        _recv_until(ws_tech1, "maintenance_log.recorded")
        assert ws_tech2.receive(timeout=0.3) is None

        # 5. Reconnect safety: close Tech1 socket, verify hub cleans up and reconnect succeeds
        ws_tech1.close()
        time.sleep(0.25)
        count_before_reconnect = realtime_hub.connected_count()
        ws_tech1_re = WSClient.connect(f"{live_ws_server['base_ws']}?token={tech1_tok}")
        try:
            hello_re = _recv_until(ws_tech1_re, "connection.established")
            assert hello_re["data"]["user_id"] == tech1_id
            assert realtime_hub.connected_count() == count_before_reconnect + 1
        finally:
            ws_tech1_re.close()
    finally:
        for sock_conn in (ws_mgr, ws_tech1, ws_tech2):
            try:
                sock_conn.close()
            except Exception:
                pass
