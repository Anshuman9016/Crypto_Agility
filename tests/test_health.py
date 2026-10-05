from unittest.mock import patch


def test_root_endpoint(client):
    """Test the root endpoint returns app metadata."""
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "online"
    assert "app" in data
    assert "version" in data


def test_health_endpoint_healthy(client):
    """Test health endpoint when database connectivity succeeds."""
    with patch("crypto_agility.main.check_db_health", return_value=True):
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["database_connected"] is True
        assert data["app_name"] == "Crypto-Agility Orchestrator"


def test_health_endpoint_degraded(client):
    """Test health endpoint when database connectivity fails."""
    with patch("crypto_agility.main.check_db_health", return_value=False):
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "degraded"
        assert data["database_connected"] is False
