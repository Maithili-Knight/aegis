from app.extensions import db
from app.models import Alert, Asset, SensorThresholdAudit, User


def test_threshold_endpoints_require_admin_rbac(
    client, admin_headers, manager_headers, technician_headers, sample_asset
):
    # Unauthenticated
    assert client.get("/api/thresholds").status_code == 401

    payload = {
        "asset_id": sample_asset.id,
        "sensor_type": "PS1",
        "unit": "bar",
        "min_value": 120.0,
        "max_value": 210.0,
        "warning_threshold": 175.0,
        "critical_threshold": 195.0,
    }

    for non_admin_headers in (manager_headers, technician_headers):
        assert client.get("/api/thresholds", headers=non_admin_headers).status_code == 403
        assert (
            client.post("/api/thresholds", headers=non_admin_headers, json=payload).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/thresholds/effective/{sample_asset.id}", headers=non_admin_headers
            ).status_code
            == 403
        )
        assert (
            client.get("/api/thresholds/audits", headers=non_admin_headers).status_code == 403
        )
        assert (
            client.post(
                "/api/thresholds/demo-defaults",
                headers=non_admin_headers,
                json={"asset_type": "HYDRAULIC_PUMP"},
            ).status_code
            == 403
        )

    created = client.post("/api/thresholds", headers=admin_headers, json=payload)
    assert created.status_code == 201
    t_id = created.get_json()["data"]["threshold"]["id"]

    for non_admin_headers in (manager_headers, technician_headers):
        assert (
            client.patch(
                f"/api/thresholds/{t_id}",
                headers=non_admin_headers,
                json={"warning_threshold": 180.0},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/thresholds/{t_id}/deactivate", headers=non_admin_headers
            ).status_code
            == 403
        )


def test_threshold_validation_consistency_and_uniqueness(
    client, admin_headers, sample_asset
):
    # Neither asset_id nor asset_type
    assert (
        client.post(
            "/api/thresholds",
            headers=admin_headers,
            json={
                "sensor_type": "PS1",
                "min_value": 0.0,
                "max_value": 200.0,
                "warning_threshold": 150.0,
                "critical_threshold": 180.0,
            },
        ).status_code
        == 400
    )

    # Both asset_id and asset_type
    assert (
        client.post(
            "/api/thresholds",
            headers=admin_headers,
            json={
                "asset_id": sample_asset.id,
                "asset_type": "HYDRAULIC_PUMP",
                "sensor_type": "PS1",
                "min_value": 0.0,
                "max_value": 200.0,
                "warning_threshold": 150.0,
                "critical_threshold": 180.0,
            },
        ).status_code
        == 400
    )

    # Non-existent asset
    assert (
        client.post(
            "/api/thresholds",
            headers=admin_headers,
            json={
                "asset_id": 999999,
                "sensor_type": "PS1",
                "min_value": 0.0,
                "max_value": 200.0,
                "warning_threshold": 150.0,
                "critical_threshold": 180.0,
            },
        ).status_code
        == 404
    )

    # min_value >= max_value
    assert (
        client.post(
            "/api/thresholds",
            headers=admin_headers,
            json={
                "asset_id": sample_asset.id,
                "sensor_type": "PS1",
                "min_value": 200.0,
                "max_value": 100.0,
                "warning_threshold": 150.0,
                "critical_threshold": 180.0,
            },
        ).status_code
        == 400
    )

    # ABOVE mode requires warning < critical
    assert (
        client.post(
            "/api/thresholds",
            headers=admin_headers,
            json={
                "asset_id": sample_asset.id,
                "sensor_type": "TS1",
                "comparison_mode": "ABOVE",
                "min_value": 20.0,
                "max_value": 80.0,
                "warning_threshold": 65.0,
                "critical_threshold": 55.0,
            },
        ).status_code
        == 400
    )

    # BELOW mode requires critical < warning
    assert (
        client.post(
            "/api/thresholds",
            headers=admin_headers,
            json={
                "asset_id": sample_asset.id,
                "sensor_type": "SE",
                "comparison_mode": "BELOW",
                "min_value": 0.0,
                "max_value": 100.0,
                "warning_threshold": 20.0,
                "critical_threshold": 40.0,
            },
        ).status_code
        == 400
    )

    # Threshold outside [min, max]
    assert (
        client.post(
            "/api/thresholds",
            headers=admin_headers,
            json={
                "asset_id": sample_asset.id,
                "sensor_type": "VS1",
                "min_value": 0.4,
                "max_value": 2.5,
                "warning_threshold": 1.2,
                "critical_threshold": 3.0,
            },
        ).status_code
        == 400
    )

    # Unit mismatch against known sensor
    assert (
        client.post(
            "/api/thresholds",
            headers=admin_headers,
            json={
                "asset_id": sample_asset.id,
                "sensor_type": "PS1",
                "unit": "W",
                "min_value": 100.0,
                "max_value": 200.0,
                "warning_threshold": 175.0,
                "critical_threshold": 190.0,
            },
        ).status_code
        == 400
    )

    # Valid creation succeeds; duplicate scope_key returns 409
    valid_payload = {
        "asset_id": sample_asset.id,
        "sensor_type": "PS1",
        "min_value": 120.0,
        "max_value": 210.0,
        "warning_threshold": 175.0,
        "critical_threshold": 195.0,
    }
    first = client.post("/api/thresholds", headers=admin_headers, json=valid_payload)
    assert first.status_code == 201

    dup = client.post("/api/thresholds", headers=admin_headers, json=valid_payload)
    assert dup.status_code == 409
    assert dup.get_json()["error"]["code"] == "THRESHOLD_ALREADY_EXISTS"


def test_demo_defaults_labelling_and_per_asset_override_precedence(
    client, admin_headers
):
    admin_user = User.query.filter_by(email="admin@test.local").first()

    pump_a = Asset(
        asset_code="PUMP-OVR-A",
        name="Override Pump A",
        asset_type="HYDRAULIC_PUMP",
        location="Bay A",
        criticality="HIGH",
        status="OPERATIONAL",
    )
    pump_b = Asset(
        asset_code="PUMP-OVR-B",
        name="Baseline Pump B",
        asset_type="HYDRAULIC_PUMP",
        location="Bay B",
        criticality="MEDIUM",
        status="OPERATIONAL",
    )
    db.session.add_all([pump_a, pump_b])
    db.session.commit()

    # Populate verified UCI dataset demonstration defaults
    demo_resp = client.post(
        "/api/thresholds/demo-defaults",
        headers=admin_headers,
        json={"asset_type": "HYDRAULIC_PUMP"},
    )
    assert demo_resp.status_code == 201
    assert demo_resp.get_json()["data"]["created_count"] == 17
    assert demo_resp.get_json()["data"]["is_demo_default"] is True
    assert demo_resp.get_json()["data"]["config_source"] == "UCI_DATASET_447_DEMO"

    listed_demo = client.get(
        "/api/thresholds?asset_type=HYDRAULIC_PUMP&is_demo_default=true",
        headers=admin_headers,
    ).get_json()["data"]["thresholds"]
    assert len(listed_demo) == 17
    assert all(row["is_demo_default"] is True for row in listed_demo)

    # Admin overrides PS1 strictly for pump_a only (demo default for HYDRAULIC_PUMP has warn=185, crit=190)
    ovr_resp = client.post(
        "/api/thresholds",
        headers=admin_headers,
        json={
            "asset_id": pump_a.id,
            "sensor_type": "PS1",
            "min_value": 120.0,
            "max_value": 220.0,
            "warning_threshold": 170.0,
            "critical_threshold": 180.0,
            "notes": "Tighter pressure guard for older seal.",
        },
    )
    assert ovr_resp.status_code == 201
    ovr = ovr_resp.get_json()["data"]["threshold"]
    assert ovr["updated_by"] == admin_user.id
    assert ovr["is_demo_default"] is False
    assert ovr["config_source"] == "ADMIN_CONFIGURED"

    # Effective view confirms pump_a resolves ASSET_OVERRIDE on PS1 and ASSET_TYPE_DEFAULT on VS1
    eff = client.get(
        f"/api/thresholds/effective/{pump_a.id}", headers=admin_headers
    ).get_json()["data"]
    eff_by_sensor = {item["sensor_type"]: item for item in eff["effective_thresholds"]}
    assert eff_by_sensor["PS1"]["source"] == "ASSET_OVERRIDE"
    assert eff_by_sensor["VS1"]["source"] == "ASSET_TYPE_DEFAULT"

    # 175 bar exceeds pump_a override warning (170), triggers 1 HIGH alert on pump_a
    ing_a1 = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": pump_a.id,
            "sensor_type": "PS1",
            "value": 175.0,
            "ingestion_id": "ovr-a-1",
        },
    )
    assert ing_a1.status_code == 201
    assert ing_a1.get_json()["data"]["alerts_triggered"] == 1
    assert ing_a1.get_json()["data"]["threshold_evaluations"][0]["status"] == "WARNING"
    assert (
        Alert.query.filter_by(asset_id=pump_a.id, alert_type="THRESHOLD_PS1").first().severity
        == "HIGH"
    )

    # Same 175 bar on pump_b uses HYDRAULIC_PUMP default (warn=185) -> NORMAL, 0 alerts
    ing_b1 = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": pump_b.id,
            "sensor_type": "PS1",
            "value": 175.0,
            "ingestion_id": "ovr-b-1",
        },
    )
    assert ing_b1.status_code == 201
    assert ing_b1.get_json()["data"]["alerts_triggered"] == 0
    assert ing_b1.get_json()["data"]["threshold_evaluations"][0]["status"] == "NORMAL"

    # Escalate pump_a to 182 bar (>= critical 180) -> escalates existing alert without duplicate row
    ing_a2 = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": pump_a.id,
            "sensor_type": "PS1",
            "value": 182.0,
            "ingestion_id": "ovr-a-2",
        },
    )
    assert ing_a2.status_code == 201
    assert ing_a2.get_json()["data"]["alerts_triggered"] == 0
    assert ing_a2.get_json()["data"]["threshold_evaluations"][0]["status"] == "CRITICAL"
    alerts_a = Alert.query.filter_by(asset_id=pump_a.id, alert_type="THRESHOLD_PS1").all()
    assert len(alerts_a) == 1
    assert alerts_a[0].severity == "CRITICAL"

    # Reading beyond override max_value (225 > 220) rejected with 400
    bad_range = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": pump_a.id,
            "sensor_type": "PS1",
            "value": 225.0,
            "ingestion_id": "ovr-a-3",
        },
    )
    assert bad_range.status_code == 400
    assert bad_range.get_json()["error"]["code"] == "PHYSICAL_LIMIT_EXCEEDED"


def test_missing_or_deactivated_threshold_never_silently_normal(
    client, admin_headers
):
    centrifugal = Asset(
        asset_code="PUMP-CENT-01",
        name="Centrifugal Feed Pump",
        asset_type="CENTRIFUGAL_PUMP",
        location="Plant 2",
        criticality="MEDIUM",
        status="OPERATIONAL",
    )
    db.session.add(centrifugal)
    db.session.commit()

    # No threshold configured for CENTRIFUGAL_PUMP -> must NOT silently return NORMAL
    ing1 = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": centrifugal.id,
            "sensor_type": "PS1",
            "value": 160.0,
            "ingestion_id": "cent-1",
        },
    )
    assert ing1.status_code == 201
    data1 = ing1.get_json()["data"]
    assert data1["unconfigured_count"] == 1
    assert data1["unconfigured_sensors"] == ["PS1"]
    assert data1["alerts_triggered"] == 1
    eval1 = data1["threshold_evaluations"][0]
    assert eval1["status"] == "UNCONFIGURED"
    assert eval1["threshold_source"] == "MISSING_CONFIGURATION"
    assert eval1["configuration_reason"] == "NO_THRESHOLD_CONFIGURED"

    # Repeated missing-threshold telemetry deduplicates missing-config alert
    ing2 = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": centrifugal.id,
            "sensor_type": "PS1",
            "value": 161.0,
            "ingestion_id": "cent-2",
        },
    )
    assert ing2.status_code == 201
    assert ing2.get_json()["data"]["alerts_triggered"] == 0
    assert (
        Alert.query.filter_by(
            asset_id=centrifugal.id, alert_type="THRESHOLD_CONFIG_MISSING_PS1"
        ).count()
        == 1
    )

    # Admin configures threshold for centrifugal PS1, then deactivates it
    created = client.post(
        "/api/thresholds",
        headers=admin_headers,
        json={
            "asset_id": centrifugal.id,
            "sensor_type": "PS1",
            "min_value": 50.0,
            "max_value": 250.0,
            "warning_threshold": 180.0,
            "critical_threshold": 210.0,
        },
    ).get_json()["data"]["threshold"]

    deact = client.post(
        f"/api/thresholds/{created['id']}/deactivate",
        headers=admin_headers,
        json={"reason": "Sensor gauge scheduled for recalibration."},
    )
    assert deact.status_code == 200
    assert deact.get_json()["data"]["threshold"]["enabled"] is False

    # Ingesting while deactivated returns UNCONFIGURED with ASSET_THRESHOLD_DEACTIVATED
    ing3 = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": centrifugal.id,
            "sensor_type": "PS1",
            "value": 162.0,
            "ingestion_id": "cent-3",
        },
    )
    assert ing3.status_code == 201
    eval3 = ing3.get_json()["data"]["threshold_evaluations"][0]
    assert eval3["status"] == "UNCONFIGURED"
    assert eval3["configuration_reason"] == "ASSET_THRESHOLD_DEACTIVATED"

    # Reactivate restores active threshold checks
    act = client.post(
        f"/api/thresholds/{created['id']}/activate",
        headers=admin_headers,
        json={"reason": "Calibration completed."},
    )
    assert act.status_code == 200
    assert act.get_json()["data"]["threshold"]["enabled"] is True

    ing4 = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": centrifugal.id,
            "sensor_type": "PS1",
            "value": 162.0,
            "ingestion_id": "cent-4",
        },
    )
    assert ing4.status_code == 201
    assert ing4.get_json()["data"]["threshold_evaluations"][0]["status"] == "NORMAL"


def test_historical_alerts_preserved_and_audit_history_recorded(
    client, admin_headers, manager_headers, sample_asset
):
    admin_user = User.query.filter_by(email="admin@test.local").first()

    # Configure per-asset VS1 threshold
    create_resp = client.post(
        "/api/thresholds",
        headers=admin_headers,
        json={
            "asset_id": sample_asset.id,
            "sensor_type": "VS1",
            "min_value": 0.4,
            "max_value": 3.0,
            "warning_threshold": 1.1,
            "critical_threshold": 1.6,
            "reason": "Initial commissioned limit.",
        },
    )
    assert create_resp.status_code == 201
    t_id = create_resp.get_json()["data"]["threshold"]["id"]

    # Trigger an alert, resolve it (historical alert), then trigger another open alert
    client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": sample_asset.id,
            "sensor_type": "VS1",
            "value": 1.4,
            "ingestion_id": "hist-vs1-1",
        },
    )
    first_alert = Alert.query.filter_by(
        asset_id=sample_asset.id, alert_type="THRESHOLD_VS1"
    ).first()
    assert first_alert is not None
    client.patch(
        f"/api/alerts/{first_alert.id}",
        headers=manager_headers,
        json={"status": "RESOLVED"},
    )

    client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": sample_asset.id,
            "sensor_type": "VS1",
            "value": 1.75,
            "ingestion_id": "hist-vs1-2",
        },
    )
    assert Alert.query.filter_by(asset_id=sample_asset.id, alert_type="THRESHOLD_VS1").count() == 2

    # Admin updates threshold to higher limits and then deactivates it
    upd = client.patch(
        f"/api/thresholds/{t_id}",
        headers=admin_headers,
        json={
            "warning_threshold": 2.0,
            "critical_threshold": 2.5,
            "reason": "Updated after bearing mount reinforcement.",
        },
    )
    assert upd.status_code == 200
    assert upd.get_json()["data"]["threshold"]["warning_threshold"] == 2.0

    client.post(
        f"/api/thresholds/{t_id}/deactivate",
        headers=admin_headers,
        json={"reason": "Temporarily offline."},
    )

    # Historical RESOLVED and OPEN alerts MUST remain untouched
    all_vs1_alerts = (
        Alert.query.filter_by(asset_id=sample_asset.id, alert_type="THRESHOLD_VS1")
        .order_by(Alert.id.asc())
        .all()
    )
    assert len(all_vs1_alerts) == 2
    assert all_vs1_alerts[0].status == "RESOLVED"
    assert all_vs1_alerts[0].severity == "HIGH"
    assert all_vs1_alerts[1].status == "OPEN"
    assert all_vs1_alerts[1].severity == "CRITICAL"

    # Audit history records CREATED, UPDATED, DEACTIVATED with accurate diffs and actor
    audits_resp = client.get(f"/api/thresholds/{t_id}/audits", headers=admin_headers)
    assert audits_resp.status_code == 200
    audits = audits_resp.get_json()["data"]["audits"]
    actions = [a["action"] for a in audits]
    assert actions == ["DEACTIVATED", "UPDATED", "CREATED"]
    assert all(a["changed_by"] == admin_user.id for a in audits)
    assert audits[1]["previous_values"]["warning_threshold"] == 1.1
    assert audits[1]["new_values"]["warning_threshold"] == 2.0
    assert SensorThresholdAudit.query.filter_by(threshold_id=t_id).count() == 3


def test_below_comparison_mode_triggers_warning_and_critical(
    client, admin_headers
):
    custom_pump = Asset(
        asset_code="PUMP-LOW-MODE",
        name="Low Efficiency Test Pump",
        asset_type="HYDRO_UNIT",
        location="Bay 4",
        criticality="HIGH",
        status="OPERATIONAL",
    )
    db.session.add(custom_pump)
    db.session.commit()

    client.post(
        "/api/thresholds",
        headers=admin_headers,
        json={
            "asset_id": custom_pump.id,
            "sensor_type": "SE",
            "comparison_mode": "BELOW",
            "min_value": 0.0,
            "max_value": 100.6,
            "warning_threshold": 45.0,
            "critical_threshold": 30.0,
        },
    )

    warn_ing = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": custom_pump.id,
            "sensor_type": "SE",
            "value": 38.0,
            "ingestion_id": "se-warn-1",
        },
    )
    assert warn_ing.status_code == 201
    assert warn_ing.get_json()["data"]["threshold_evaluations"][0]["status"] == "WARNING"
    assert Alert.query.filter_by(asset_id=custom_pump.id, alert_type="THRESHOLD_SE").first().severity == "HIGH"

    crit_ing = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": custom_pump.id,
            "sensor_type": "SE",
            "value": 25.0,
            "ingestion_id": "se-crit-1",
        },
    )
    assert crit_ing.status_code == 201
    assert crit_ing.get_json()["data"]["threshold_evaluations"][0]["status"] == "CRITICAL"
    assert Alert.query.filter_by(asset_id=custom_pump.id, alert_type="THRESHOLD_SE").first().severity == "CRITICAL"
