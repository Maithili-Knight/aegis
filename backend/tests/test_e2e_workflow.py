from datetime import timedelta

import numpy as np

from app.extensions import db
from app.models import (
    Alert,
    Asset,
    MaintenanceLog,
    Prediction,
    SensorReading,
    SensorThreshold,
    User,
    WorkOrder,
)
from app.utils.datetime_utils import utc_now
from simulator.sensor_simulator import build_asset_offsets, generate_cycle_readings


def _create_user_and_headers(client, name: str, email: str, role: str):
    user = User(name=name, email=email, role=role)
    user.set_password("Password123!")
    db.session.add(user)
    db.session.commit()
    resp = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    token = resp.get_json()["data"]["access_token"]
    return user, {"Authorization": f"Bearer {token}"}


def test_complete_e2e_sensor_to_maintenance_history_workflow(
    client, admin_headers, manager_headers, technician_headers
):
    tech_user = User.query.filter_by(email="tech@test.local").first()
    _, other_tech_headers = _create_user_and_headers(
        client, "Other Tech", "tech_other@test.local", "TECHNICIAN"
    )

    # 1. Admin creates primary critical hydraulic pump and healthy comparator pump
    primary_resp = client.post(
        "/api/assets",
        headers=admin_headers,
        json={
            "asset_code": "PUMP-E2E-001",
            "name": "Primary E2E Piston Pump",
            "asset_type": "HYDRAULIC_PUMP",
            "location": "Plant A - Line 1",
            "criticality": "CRITICAL",
            "status": "OPERATIONAL",
        },
    )
    assert primary_resp.status_code == 201
    primary_id = primary_resp.get_json()["data"]["asset"]["id"]

    healthy_resp = client.post(
        "/api/assets",
        headers=admin_headers,
        json={
            "asset_code": "PUMP-E2E-002",
            "name": "Healthy Reserve Pump",
            "asset_type": "HYDRAULIC_PUMP",
            "location": "Plant A - Line 2",
            "criticality": "LOW",
            "status": "OPERATIONAL",
        },
    )
    assert healthy_resp.status_code == 201
    healthy_id = healthy_resp.get_json()["data"]["asset"]["id"]

    # 2. Admin seeds verified UCI demo defaults & adds stricter per-asset override for VS1
    demo_resp = client.post(
        "/api/thresholds/demo-defaults",
        headers=admin_headers,
        json={"asset_type": "HYDRAULIC_PUMP"},
    )
    assert demo_resp.status_code == 201
    assert SensorThreshold.query.count() == 17

    override_resp = client.post(
        "/api/thresholds",
        headers=admin_headers,
        json={
            "asset_id": primary_id,
            "sensor_type": "VS1",
            "min_value": 0.483,
            "max_value": 2.546,
            "warning_threshold": 0.90,
            "critical_threshold": 1.40,
            "reason": "Tighter vibration limit for critical pump.",
        },
    )
    assert override_resp.status_code == 201

    # 3. Sensor ingestion + validation: reject invalid/out-of-bounds readings
    invalid_limit = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": primary_id,
            "sensor_type": "PS1",
            "value": -15.0,
            "ingestion_id": "e2e-invalid-1",
        },
    )
    assert invalid_limit.status_code == 400
    assert invalid_limit.get_json()["error"]["code"] == "PHYSICAL_LIMIT_EXCEEDED"
    assert SensorReading.query.filter_by(asset_id=primary_id).count() == 0

    # 4. Ingest simulated severe-degradation pump telemetry
    now = utc_now()
    ts1 = (now - timedelta(seconds=20)).isoformat().replace("+00:00", "Z")
    ts2 = (now - timedelta(seconds=5)).isoformat().replace("+00:00", "Z")

    for idx, (ts, extra) in enumerate(
        (
            (ts1, {"VS1": 1.45, "SE": 37.5, "FS1": 3.05}),
            (ts2, {"VS1": 1.52, "SE": 38.0, "FS1": 3.12}),
        )
    ):
        ing = client.post(
            "/api/sensors/ingest",
            headers=admin_headers,
            json={
                "asset_id": primary_id,
                "ingestion_id": f"e2e-sim-batch-{idx}",
                "source": "simulator:degrading",
                "readings": [
                    {"sensor_type": "PS1", "value": 162.0, "timestamp": ts},
                    {"sensor_type": "PS2", "value": 112.0, "timestamp": ts},
                    {"sensor_type": "PS3", "value": 1.45, "timestamp": ts},
                    {"sensor_type": "EPS1", "value": 2720.0, "timestamp": ts},
                    {"sensor_type": "FS1", "value": extra["FS1"], "timestamp": ts},
                    {"sensor_type": "VS1", "value": extra["VS1"], "timestamp": ts},
                    {"sensor_type": "SE", "value": extra["SE"], "timestamp": ts},
                ],
            },
        )
        assert ing.status_code == 201
        readings_out = ing.get_json()["data"]["readings"]
        assert all(r["is_simulated"] is True for r in readings_out)
        assert all(r["telemetry_origin"] == "SIMULATED" for r in readings_out)

    assert SensorReading.query.filter_by(asset_id=primary_id).count() == 14
    # Second VS1 spike did NOT create a duplicate THRESHOLD_VS1 alert
    assert Alert.query.filter_by(asset_id=primary_id, alert_type="THRESHOLD_VS1").count() == 1

    # 5. Anomaly detection + Pump leakage prediction + SHAP explanation
    pred_resp = client.post(f"/api/predictions/run/{primary_id}", headers=manager_headers)
    assert pred_resp.status_code == 201
    pred_data = pred_resp.get_json()["data"]
    assert pred_data["contains_simulated_readings"] is True
    assert pred_data["telemetry_origin"] == "SIMULATED"
    pred = pred_data["prediction"]
    assert pred["predicted_leakage_class"] in (0, 1, 2)
    assert "anomaly_status" in pred
    assert isinstance(pred["anomaly_status"]["anomaly_score"], float)
    assert len(pred["top_contributing_features"]) > 0
    assert pred["explanation"]
    assert Prediction.query.filter_by(asset_id=primary_id).count() == 1

    expl_resp = client.get(
        f"/api/predictions/{primary_id}/explanation", headers=technician_headers
    )
    assert expl_resp.status_code == 200
    assert (
        expl_resp.get_json()["data"]["explanation"]["prediction_id"] == pred["id"]
    )

    # 6. Alert creation & Risk prioritization (model scores vs business risk clearly separated)
    alerts_resp = client.get(
        f"/api/alerts?asset_id={primary_id}&status=OPEN", headers=manager_headers
    )
    assert alerts_resp.status_code == 200
    open_alerts = alerts_resp.get_json()["data"]["alerts"]
    assert len(open_alerts) >= 1
    primary_alert = open_alerts[0]

    prio_resp = client.get("/api/assets/prioritized", headers=manager_headers)
    assert prio_resp.status_code == 200
    ranked = prio_resp.get_json()["data"]["assets"]
    assert len(ranked) == 2
    top_item = ranked[0]
    assert top_item["asset"]["id"] == primary_id
    assert top_item["priority_rank"] == 1
    assert top_item["business_score_type"] == "BUSINESS_RISK_INDEX_0_100"
    assert top_item["model_scores"]["score_type"] == "UN_CALIBRATED_ML_MODEL_OUTPUTS"
    assert top_item["business_risk_score"] == top_item["risk_score"]
    assert top_item["business_risk_score"] > ranked[1]["business_risk_score"]

    # 7. Work-order creation (initially unassigned OPEN) & duplicate active alert guard
    wo_resp = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={
            "alert_id": primary_alert["id"],
            "priority": "CRITICAL",
            "title": "Pump vibration & leakage investigation",
            "description": "Investigate VS1 threshold breach and ML leakage prediction.",
        },
    )
    assert wo_resp.status_code == 201
    wo = wo_resp.get_json()["data"]["work_order"]
    wo_id = wo["id"]
    assert wo["status"] == "OPEN"
    assert WorkOrder.query.filter_by(alert_id=primary_alert["id"]).count() == 1

    # Duplicate active work order on same alert rejected (409)
    dup_wo = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={
            "alert_id": primary_alert["id"],
            "priority": "HIGH",
            "description": "Duplicate attempt.",
        },
    )
    assert dup_wo.status_code == 409
    assert dup_wo.get_json()["error"]["code"] == "DUPLICATE_WORK_ORDER"

    # Technician CANNOT complete or update an unassigned work order
    unassigned_complete = client.patch(
        f"/api/work-orders/{wo_id}",
        headers=technician_headers,
        json={"status": "COMPLETED"},
    )
    assert unassigned_complete.status_code == 403

    # 8. Technician assignment (OPEN -> ASSIGNED) + RBAC isolation
    assign_resp = client.patch(
        f"/api/work-orders/{wo_id}",
        headers=manager_headers,
        json={"assigned_to": tech_user.id, "version": wo["version"]},
    )
    assert assign_resp.status_code == 200
    assigned_wo = assign_resp.get_json()["data"]["work_order"]
    assert assigned_wo["status"] == "ASSIGNED"
    assert assigned_wo["assigned_to"] == tech_user.id

    # Different technician cannot view or modify assigned task
    assert client.get(f"/api/work-orders/{wo_id}", headers=other_tech_headers).status_code == 403
    assert (
        client.patch(
            f"/api/work-orders/{wo_id}",
            headers=other_tech_headers,
            json={"status": "IN_PROGRESS"},
        ).status_code
        == 403
    )

    # 9. Technician repair updates + completion
    start_resp = client.patch(
        f"/api/work-orders/{wo_id}",
        headers=technician_headers,
        json={
            "status": "IN_PROGRESS",
            "version": assigned_wo["version"],
            "notes": "Mounted vibration analyzer and isolated pressure header.",
        },
    )
    assert start_resp.status_code == 200
    in_prog_wo = start_resp.get_json()["data"]["work_order"]

    log_resp = client.post(
        f"/api/work-orders/{wo_id}/logs",
        headers=technician_headers,
        json={
            "action_type": "REPAIR_ACTION",
            "repair_action": "Replaced worn axial shaft seal and balanced coupling",
            "notes": "Post-repair VS1 dropped below 0.65 mm/s across load test.",
        },
    )
    assert log_resp.status_code == 201

    complete_resp = client.patch(
        f"/api/work-orders/{wo_id}",
        headers=technician_headers,
        json={
            "status": "COMPLETED",
            "version": in_prog_wo["version"],
            "completion_summary": "Verified nominal vibration and leakage pressure stability.",
        },
    )
    assert complete_resp.status_code == 200
    completed_wo = complete_resp.get_json()["data"]["work_order"]
    assert completed_wo["status"] == "COMPLETED"
    assert completed_wo["completed_at"] is not None

    # 10. Maintenance history preserves all prior chronological logs
    logs_resp = client.get(f"/api/work-orders/{wo_id}/logs", headers=manager_headers)
    assert logs_resp.status_code == 200
    logs = logs_resp.get_json()["data"]["logs"]
    actions = [entry["action_type"] for entry in logs]
    assert actions == [
        "STATUS_CHANGE",
        "ASSIGNMENT",
        "STATUS_CHANGE",
        "STATUS_CHANGE",
        "REPAIR_ACTION",
        "COMPLETION",
    ]
    assert any(
        "Mounted vibration analyzer" in entry["notes"] for entry in logs
    )
    assert any(
        "Replaced worn axial shaft seal" in (entry["repair_action"] or "")
        for entry in logs
    )
    assert MaintenanceLog.query.filter_by(work_order_id=wo_id).count() == 6


def test_e2e_stale_invalid_and_missing_model_safety_guards(app, client, admin_headers):
    pump = Asset(
        asset_code="PUMP-SAFE-001",
        name="Safety Guard Pump",
        asset_type="CENTRIFUGAL_PUMP",
        location="Bay Safety",
        criticality="HIGH",
        status="OPERATIONAL",
    )
    db.session.add(pump)
    db.session.commit()

    # Ingesting without configured threshold flags UNCONFIGURED (never silently NORMAL)
    old_ts = (utc_now() - timedelta(hours=2)).isoformat().replace("+00:00", "Z")
    unconf = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": pump.id,
            "ingestion_id": "safe-stale-batch",
            "source": "live_plc",
            "readings": [
                {"sensor_type": "PS1", "value": 160.0, "timestamp": old_ts},
                {"sensor_type": "EPS1", "value": 2480.0, "timestamp": old_ts},
                {"sensor_type": "FS1", "value": 6.4, "timestamp": old_ts},
            ],
        },
    )
    assert unconf.status_code == 201
    unconf_data = unconf.get_json()["data"]
    assert unconf_data["unconfigured_count"] == 3
    assert all(r["is_simulated"] is False for r in unconf_data["readings"])
    assert all(r["telemetry_origin"] == "LIVE_TELEMETRY" for r in unconf_data["readings"])

    # Stale readings cannot silently produce a trusted prediction
    stale_pred = client.post(
        f"/api/predictions/run/{pump.id}",
        headers=admin_headers,
        json={"max_staleness_seconds": 300},
    )
    assert stale_pred.status_code == 422
    assert stale_pred.get_json()["error"]["code"] == "STALE_SENSOR_DATA"
    assert Prediction.query.filter_by(asset_id=pump.id).count() == 0

    # Invalid direct cycle features rejected cleanly
    invalid_pred = client.post(
        f"/api/predictions/run/{pump.id}",
        headers=admin_headers,
        json={"cycle_features": {"PS1_mean": "BAD"}},
    )
    assert invalid_pred.status_code == 400
    assert Prediction.query.filter_by(asset_id=pump.id).count() == 0

    # Missing ML artifacts returns documented 503 MODEL_UNAVAILABLE
    original_dir = app.config["ML_MODELS_DIR"]
    app.config["ML_MODELS_DIR"] = "D:/missing_models_e2e_check"
    try:
        missing_model = client.post(
            f"/api/predictions/run/{pump.id}",
            headers=admin_headers,
            json={"allow_stale": True},
        )
        assert missing_model.status_code == 503
        assert missing_model.get_json()["error"]["code"] == "MODEL_UNAVAILABLE"
    finally:
        app.config["ML_MODELS_DIR"] = original_dir


def test_e2e_simulator_live_modes_ingest_cleanly_under_demo_thresholds(
    client, admin_headers, sample_asset
):
    offsets = build_asset_offsets(sample_asset.id, 42)
    rng = np.random.default_rng(42)
    now = utc_now()

    for idx, mode in enumerate(("NORMAL", "DEGRADING", "ANOMALOUS")):
        readings, _ = generate_cycle_readings(
            asset_id=sample_asset.id,
            mode=mode,
            cycle_index=idx,
            total_cycles=3,
            rng=rng,
            asset_offsets=offsets,
            now_utc=now,
        )
        resp = client.post(
            "/api/sensors/ingest",
            headers=admin_headers,
            json={
                "asset_id": sample_asset.id,
                "ingestion_id": f"e2e-sim-mode-{mode.lower()}",
                "source": f"simulator:{mode.lower()}",
                "readings": readings,
            },
        )
        assert resp.status_code == 201
        data = resp.get_json()["data"]
        assert all(r["is_simulated"] is True for r in data["readings"])
        if mode == "ANOMALOUS":
            assert data["alerts_triggered"] >= 1
