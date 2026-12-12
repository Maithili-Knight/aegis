from datetime import timedelta

from app.extensions import db
from app.models import Alert, Asset, Prediction, SensorReading
from app.utils.datetime_utils import utc_now


def _ingest_pump_cycle(client, admin_headers, asset_id: int, values: dict[str, float], ing_prefix: str, ts_iso: str):
    readings = [{"sensor_type": k, "value": v, "timestamp": ts_iso} for k, v in values.items()]
    resp = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": asset_id,
            "ingestion_id": ing_prefix,
            "source": "integration_test",
            "readings": readings,
        },
    )
    assert resp.status_code == 201


def test_prediction_run_history_latest_explanation_and_duplicate_alert_prevention(
    client, admin_headers, manager_headers, technician_headers, sample_asset
):
    now = utc_now()
    ts1 = (now - timedelta(seconds=30)).isoformat().replace("+00:00", "Z")
    ts2 = (now - timedelta(seconds=10)).isoformat().replace("+00:00", "Z")

    # Degraded severe-leakage-like pump telemetry across all 7 pump-circuit sensors
    severe_vals = {
        "PS1": 162.0,
        "PS2": 112.0,
        "PS3": 1.45,
        "EPS1": 2720.0,
        "FS1": 3.05,
        "VS1": 0.78,
        "SE": 37.5,
    }
    _ingest_pump_cycle(client, admin_headers, sample_asset.id, severe_vals, "pred-c1", ts1)
    _ingest_pump_cycle(
        client,
        admin_headers,
        sample_asset.id,
        {**severe_vals, "SE": 38.2, "FS1": 3.12},
        "pred-c2",
        ts2,
    )

    # TECHNICIAN is forbidden from running predictions
    tech_run = client.post(f"/api/predictions/run/{sample_asset.id}", headers=technician_headers)
    assert tech_run.status_code == 403

    # MAINTENANCE_MANAGER runs prediction successfully
    run_resp = client.post(f"/api/predictions/run/{sample_asset.id}", headers=manager_headers)
    assert run_resp.status_code == 201
    pred = run_resp.get_json()["data"]["prediction"]

    assert pred["asset_id"] == sample_asset.id
    assert pred["predicted_leakage_class"] in (0, 1, 2)
    assert pred["predicted_condition"] in ("NO_LEAKAGE", "WEAK_LEAKAGE", "SEVERE_LEAKAGE")
    assert set(pred["class_probabilities"].keys()) == {"0", "1", "2"}
    assert 0.0 <= pred["derived_health_score"] <= 100.0
    assert pred["model_version"] == "v1.0.0"
    assert len(pred["top_contributing_features"]) > 0
    assert "not a calibrated" in pred["score_disclaimer"].lower()
    assert pred["data_validity_status"] in ("VALID", "PARTIAL_IMPUTED")
    assert Prediction.query.filter_by(asset_id=sample_asset.id).count() == 1

    alerts_after_first = Alert.query.filter_by(asset_id=sample_asset.id).count()

    # Running prediction again must NOT create duplicate open alerts of the same alert_type
    run_again = client.post(f"/api/predictions/run/{sample_asset.id}", headers=admin_headers)
    assert run_again.status_code == 201
    assert Alert.query.filter_by(asset_id=sample_asset.id).count() == alerts_after_first

    # Read endpoints accessible to TECHNICIAN
    hist = client.get(f"/api/predictions/{sample_asset.id}", headers=technician_headers)
    assert hist.status_code == 200
    assert len(hist.get_json()["data"]["predictions"]) == 2

    latest = client.get(f"/api/predictions/{sample_asset.id}/latest", headers=technician_headers)
    assert latest.status_code == 200
    assert latest.get_json()["data"]["prediction"]["id"] == run_again.get_json()["data"]["prediction"]["id"]

    expl = client.get(f"/api/predictions/{sample_asset.id}/explanation", headers=technician_headers)
    assert expl.status_code == 200
    assert len(expl.get_json()["data"]["explanation"]["top_contributing_features"]) > 0


def test_prediction_insufficient_stale_and_model_unavailable_handling(
    app, client, admin_headers, sample_asset
):
    # 1. Unknown asset
    assert client.post("/api/predictions/run/99999", headers=admin_headers).status_code == 404
    assert client.get("/api/predictions/99999/latest", headers=admin_headers).status_code == 404

    # 2. Asset with no readings -> 422 INSUFFICIENT_DATA
    no_data = client.post(f"/api/predictions/run/{sample_asset.id}", headers=admin_headers)
    assert no_data.status_code == 422
    assert no_data.get_json()["error"]["code"] == "INSUFFICIENT_DATA"

    # 3. Asset with stale readings -> 422 STALE_SENSOR_DATA unless allow_stale=True
    old_ts = (utc_now() - timedelta(hours=3)).isoformat().replace("+00:00", "Z")
    _ingest_pump_cycle(
        client,
        admin_headers,
        sample_asset.id,
        {"PS1": 159.0, "EPS1": 2468.0, "FS1": 6.6, "SE": 59.5},
        "stale-c1",
        old_ts,
    )
    stale_resp = client.post(
        f"/api/predictions/run/{sample_asset.id}",
        headers=admin_headers,
        json={"max_staleness_seconds": 300},
    )
    assert stale_resp.status_code == 422
    assert stale_resp.get_json()["error"]["code"] == "STALE_SENSOR_DATA"

    allow_stale_resp = client.post(
        f"/api/predictions/run/{sample_asset.id}",
        headers=admin_headers,
        json={"max_staleness_seconds": 300, "allow_stale": True},
    )
    assert allow_stale_resp.status_code == 201
    assert allow_stale_resp.get_json()["data"]["prediction"]["data_validity_status"] == "STALE_DATA"

    # 4. Missing model artifacts -> graceful 503 MODEL_UNAVAILABLE
    original_dir = app.config["ML_MODELS_DIR"]
    app.config["ML_MODELS_DIR"] = "D:/non_existent_models_dir_12345"
    try:
        err_resp = client.post(
            f"/api/predictions/run/{sample_asset.id}",
            headers=admin_headers,
            json={"allow_stale": True},
        )
        assert err_resp.status_code == 503
        assert err_resp.get_json()["error"]["code"] == "MODEL_UNAVAILABLE"
    finally:
        app.config["ML_MODELS_DIR"] = original_dir


def test_alerts_endpoints_rbac_and_prioritized_assets(
    client, admin_headers, manager_headers, technician_headers, sample_asset
):
    # Create a second low-criticality healthy asset
    low_asset = Asset(
        asset_code="PUMP-LOW-002",
        name="Low Risk Auxiliary Pump",
        asset_type="CENTRIFUGAL_PUMP",
        location="Bay 9",
        criticality="LOW",
        status="OPERATIONAL",
    )
    db.session.add(low_asset)
    db.session.commit()

    # Trigger duplicate-prevented threshold alerts on sample_asset via repeated VS1 spikes
    now = utc_now()
    for i in range(2):
        ts = (now - timedelta(seconds=10 - i)).isoformat().replace("+00:00", "Z")
        _ingest_pump_cycle(
            client,
            admin_headers,
            sample_asset.id,
            {"VS1": 1.85, "PS1": 160.0, "FS1": 3.0, "SE": 35.0},
            f"alert-spike-{i}",
            ts,
        )

    assert Alert.query.filter_by(asset_id=sample_asset.id, alert_type="THRESHOLD_VS1").count() == 1

    alerts_resp = client.get(f"/api/alerts?asset_id={sample_asset.id}&status=OPEN", headers=technician_headers)
    assert alerts_resp.status_code == 200
    alerts = alerts_resp.get_json()["data"]["alerts"]
    assert len(alerts) == 1
    alert_id = alerts[0]["id"]

    assert client.get(f"/api/alerts/{alert_id}", headers=technician_headers).status_code == 200
    assert client.get("/api/alerts/999999", headers=technician_headers).status_code == 404

    # TECHNICIAN cannot update alert status
    assert (
        client.patch(
            f"/api/alerts/{alert_id}",
            headers=technician_headers,
            json={"status": "ACKNOWLEDGED"},
        ).status_code
        == 403
    )

    # MANAGER can acknowledge and resolve alert
    ack_resp = client.patch(
        f"/api/alerts/{alert_id}",
        headers=manager_headers,
        json={"status": "ACKNOWLEDGED"},
    )
    assert ack_resp.status_code == 200
    assert ack_resp.get_json()["data"]["alert"]["status"] == "ACKNOWLEDGED"

    # Prioritized assets ranks high-criticality alerted sample_asset above healthy low_asset
    prio_resp = client.get("/api/assets/prioritized", headers=technician_headers)
    assert prio_resp.status_code == 200
    prio_data = prio_resp.get_json()["data"]
    assert "formula" in prio_data
    ranked = prio_data["assets"]
    assert len(ranked) == 2
    assert ranked[0]["asset"]["id"] == sample_asset.id
    assert ranked[0]["priority_rank"] == 1
    assert ranked[0]["risk_score"] > ranked[1]["risk_score"]
