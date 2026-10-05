import pytest
from httpx import ASGITransport, AsyncClient
from testbed.workload_service.main import app as workload_app


@pytest.mark.asyncio
async def test_workload_health():
    """Verify workload service /health endpoint."""
    async with AsyncClient(
        transport=ASGITransport(app=workload_app), base_url="http://test"
    ) as client:
        response = await client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "service" in data


@pytest.mark.asyncio
async def test_workload_metrics():
    """Verify workload service /metrics exposes Prometheus format."""
    async with AsyncClient(
        transport=ASGITransport(app=workload_app), base_url="http://test"
    ) as client:
        # Generate at least one request to populate metrics
        await client.get("/health")
        response = await client.get("/metrics")
        assert response.status_code == 200
        assert "http_requests_total" in response.text


@pytest.mark.asyncio
async def test_workload_api_leaf_node():
    """Verify workload service /api returns clean response when no downstream services are configured."""
    async with AsyncClient(
        transport=ASGITransport(app=workload_app), base_url="http://test"
    ) as client:
        response = await client.get("/api")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert "downstream_results" in data
