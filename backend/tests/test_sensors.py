from app.models import Alert, SensorReading


def test_ingest_single_and_batch_readings_and_query_latest(
    client, admin_headers, technician_headers, sample_asset
):
    single_resp = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": sample_asset.id,
            "sensor_type": "PS1",
            "value": 160.25,
            "unit": "bar",
            "timestamp": "2026-12-12T10:00:00+05:30",
            "source": "simulator",
            "ingestion_id": "ing-001",
        },
    )
    assert single_resp.status_code == 201
    reading = single_resp.get_json()["data"]["readings"][0]
    # Verify +05:30 timestamp was normalized to UTC
    assert reading["timestamp"] == "2026-12-12T04:30:00Z"

    batch_resp = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={
            "asset_id": sample_asset.id,
            "ingestion_id": "ing-batch-002",
            "source": "simulator",
            "readings": [
                {"sensor_type": "PS1", "value": 162.10, "timestamp": "2026-12-12T04:31:00Z"},
                {"sensor_type": "VS1", "value": 1.65, "timestamp": "2026-12-12T04:31:00Z"},
            ],
        },
    )
    assert batch_resp.status_code == 201
    assert batch_resp.get_json()["data"]["ingested_count"] == 2
    # VS1 = 1.65 exceeds 1.2 mm/s threshold and should generate an alert
    assert batch_resp.get_json()["data"]["alerts_triggered"] == 1
    assert Alert.query.filter_by(asset_id=sample_asset.id).count() == 1

    history_resp = client.get(
        f"/api/sensors/{sample_asset.id}?sensor_type=PS1",
        headers=technician_headers,
    )
    assert history_resp.status_code == 200
    assert len(history_resp.get_json()["data"]["readings"]) == 2

    latest_resp = client.get(
        f"/api/sensors/{sample_asset.id}/latest",
        headers=technician_headers,
    )
    assert latest_resp.status_code == 200
    latest_by_type = {r["sensor_type"]: r for r in latest_resp.get_json()["data"]["readings"]}
    assert latest_by_type["PS1"]["value"] == 162.10
    assert latest_by_type["VS1"]["value"] == 1.65


def test_idempotency_prevents_duplicate_sensor_submissions(client, admin_headers, sample_asset):
    payload = {
        "asset_id": sample_asset.id,
        "sensor_type": "EPS1",
        "value": 2480.0,
        "ingestion_id": "idem-key-123",
    }
    first = client.post("/api/sensors/ingest", headers=admin_headers, json=payload)
    assert first.status_code == 201

    duplicate = client.post("/api/sensors/ingest", headers=admin_headers, json=payload)
    assert duplicate.status_code == 409
    assert duplicate.get_json()["error"]["code"] == "DUPLICATE_SUBMISSION"
    assert SensorReading.query.filter_by(asset_id=sample_asset.id).count() == 1


def test_sensor_validation_rules(client, admin_headers, technician_headers, sample_asset):
    # Unauthorized role
    unauth = client.post(
        "/api/sensors/ingest",
        headers=technician_headers,
        json={"asset_id": sample_asset.id, "sensor_type": "PS1", "value": 150.0, "ingestion_id": "t1"},
    )
    assert unauth.status_code == 403

    # Non-existent asset
    missing_asset = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={"asset_id": 99999, "sensor_type": "PS1", "value": 150.0, "ingestion_id": "t2"},
    )
    assert missing_asset.status_code == 404

    # Non-numeric / boolean / non-finite
    for bad_val in ("invalid", True, float("nan")):
        # Use raw string payload for NaN check or Python json serializer rejection test
        if isinstance(bad_val, float):
            resp = client.post(
                "/api/sensors/ingest",
                headers={**admin_headers, "Content-Type": "application/json"},
                data=f'{{"asset_id": {sample_asset.id}, "sensor_type": "PS1", "value": NaN, "ingestion_id": "t3"}}',
            )
        else:
            resp = client.post(
                "/api/sensors/ingest",
                headers=admin_headers,
                json={"asset_id": sample_asset.id, "sensor_type": "PS1", "value": bad_val, "ingestion_id": "t3"},
            )
        assert resp.status_code == 400

    # Physical limit exceeded
    out_of_bounds = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={"asset_id": sample_asset.id, "sensor_type": "PS1", "value": -10.0, "ingestion_id": "t4"},
    )
    assert out_of_bounds.status_code == 400
    assert out_of_bounds.get_json()["error"]["code"] == "PHYSICAL_LIMIT_EXCEEDED"

    # Missing ingestion_id
    missing_idem = client.post(
        "/api/sensors/ingest",
        headers=admin_headers,
        json={"asset_id": sample_asset.id, "sensor_type": "PS1", "value": 155.0},
    )
    assert missing_idem.status_code == 400
    assert missing_idem.get_json()["error"]["code"] == "MISSING_INGESTION_ID"


def test_sensor_query_for_invalid_asset_returns_404(client, admin_headers):
    assert client.get("/api/sensors/99999", headers=admin_headers).status_code == 404
    assert client.get("/api/sensors/99999/latest", headers=admin_headers).status_code == 404
