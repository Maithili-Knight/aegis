def test_health_check_returns_ok(client):
    response = client.get("/api/health")
    assert response.status_code == 200

    payload = response.get_json()
    assert payload["status"] == "success"
    assert payload["data"]["service"] == "aegis-api"
    assert payload["data"]["database"] == "connected"
    assert payload["data"]["environment"] == "testing"


def test_unknown_route_returns_consistent_404_envelope(client):
    response = client.get("/api/non-existent-endpoint")
    assert response.status_code == 404

    payload = response.get_json()
    assert payload["status"] == "error"
    assert payload["error"]["code"] == "NOT_FOUND"
