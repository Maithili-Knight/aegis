def test_admin_can_create_update_and_delete_asset(client, admin_headers):
    create_resp = client.post(
        "/api/assets",
        headers=admin_headers,
        json={
            "asset_code": "pump-hyd-100",
            "name": "Primary Hydraulic Pump",
            "asset_type": "HYDRAULIC_PUMP",
            "location": "Line A",
            "manufacturer": "Bosch Rexroth",
            "model": "A10VSO",
            "installation_date": "2024-05-01",
            "criticality": "CRITICAL",
        },
    )
    assert create_resp.status_code == 201
    asset = create_resp.get_json()["data"]["asset"]
    assert asset["asset_code"] == "PUMP-HYD-100"
    asset_id = asset["id"]

    update_resp = client.put(
        f"/api/assets/{asset_id}",
        headers=admin_headers,
        json={"status": "WARNING", "location": "Line B"},
    )
    assert update_resp.status_code == 200
    assert update_resp.get_json()["data"]["asset"]["status"] == "WARNING"
    assert update_resp.get_json()["data"]["asset"]["location"] == "Line B"

    delete_resp = client.delete(f"/api/assets/{asset_id}", headers=admin_headers)
    assert delete_resp.status_code == 200

    assert client.get(f"/api/assets/{asset_id}", headers=admin_headers).status_code == 404


def test_duplicate_asset_code_returns_409(client, admin_headers, sample_asset):
    resp = client.post(
        "/api/assets",
        headers=admin_headers,
        json={
            "asset_code": sample_asset.asset_code,
            "name": "Duplicate Pump",
            "asset_type": "HYDRAULIC_PUMP",
            "location": "Bay 2",
        },
    )
    assert resp.status_code == 409
    assert resp.get_json()["error"]["code"] == "ASSET_CODE_EXISTS"


def test_non_admin_cannot_mutate_assets_but_can_read(
    client, manager_headers, technician_headers, sample_asset
):
    for headers in (manager_headers, technician_headers):
        list_resp = client.get("/api/assets", headers=headers)
        assert list_resp.status_code == 200
        assert len(list_resp.get_json()["data"]["assets"]) == 1

        get_resp = client.get(f"/api/assets/{sample_asset.id}", headers=headers)
        assert get_resp.status_code == 200

        post_resp = client.post(
            "/api/assets",
            headers=headers,
            json={
                "asset_code": "UNAUTH-01",
                "name": "Blocked",
                "asset_type": "HYDRAULIC_PUMP",
                "location": "Bay 3",
            },
        )
        assert post_resp.status_code == 403

        put_resp = client.put(
            f"/api/assets/{sample_asset.id}",
            headers=headers,
            json={"status": "CRITICAL"},
        )
        assert put_resp.status_code == 403

        del_resp = client.delete(f"/api/assets/{sample_asset.id}", headers=headers)
        assert del_resp.status_code == 403


def test_invalid_asset_id_returns_404(client, admin_headers):
    assert client.get("/api/assets/999999", headers=admin_headers).status_code == 404
    assert client.put("/api/assets/999999", headers=admin_headers, json={"name": "X"}).status_code == 404
    assert client.delete("/api/assets/999999", headers=admin_headers).status_code == 404
