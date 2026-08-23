def test_health_endpoint(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_readiness_endpoint(client):
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.get_json()["status"] == "ready"


def test_404_json_error(client):
    response = client.get("/api/nonexistent_route")
    assert response.status_code == 404
    assert response.get_json()["success"] is False
    assert "not found" in response.get_json()["error"].lower()


def test_401_unauthorized_api(client):
    response = client.delete("/api/complaint/123")
    assert response.status_code == 401
    assert response.get_json()["success"] is False


def test_admin_access_forbidden_without_auth(client):
    response = client.post("/api/ask", json={"question": "total"})
    assert response.status_code == 403
