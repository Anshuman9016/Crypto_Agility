import pytest
from crypto_agility.schemas import (
    DiscoveredServiceSchema,
    ServiceEndpointSchema,
    CryptoObservationSchema,
    DiscoveryReportSchema,
)
from crypto_agility.discovery import discovery_engine
from crypto_agility.inventory import inventory_service
from crypto_agility.models import Service, Environment, Dependency


def test_discovery_engine_normalization():
    """Verify DiscoveryEngine returns cleanly validated Pydantic models."""
    report = discovery_engine.discover_all(namespace="crypto-testbed", environment_name="test-env")
    assert isinstance(report, DiscoveryReportSchema)
    assert report.discovered_count >= 3
    assert len(report.services) == report.discovered_count

    service_names = {s.name for s in report.services}
    assert "service-a" in service_names
    assert "service-b" in service_names
    assert "client-service" in service_names


def test_inventory_sync_and_persistence(test_db_session):
    """Verify that a discovery report correctly persists into database tables."""
    report = discovery_engine.discover_all(namespace="crypto-testbed", environment_name="test-env")
    persisted = inventory_service.sync_discovery_report(test_db_session, report)

    assert len(persisted) == len(report.services)

    # Verify Environment
    env = test_db_session.query(Environment).filter_by(name="test-env").first()
    assert env is not None
    assert env.namespace == "crypto-testbed"

    # Verify Service records
    services = test_db_session.query(Service).filter_by(environment_id=env.id).all()
    assert len(services) == len(report.services)

    # Verify Dependency records
    deps = test_db_session.query(Dependency).all()
    assert len(deps) >= 2  # client-service -> service-a, service-a -> service-b, etc.


def test_inventory_list_and_get_by_id(test_db_session):
    """Verify inventory retrieval through inventory service."""
    report = discovery_engine.discover_all(namespace="crypto-testbed", environment_name="test-env")
    inventory_service.sync_discovery_report(test_db_session, report)

    all_services = inventory_service.list_services(test_db_session)
    assert len(all_services) == len(report.services)

    first_svc_id = all_services[0].id
    svc_detail = inventory_service.get_service_by_id(test_db_session, first_svc_id)
    assert svc_detail is not None
    assert svc_detail.id == first_svc_id
    assert svc_detail.name == all_services[0].name


def test_discovery_and_inventory_api_endpoints(client):
    """Verify discovery trigger and inventory retrieval via REST endpoints."""
    # 1. Trigger discovery
    resp = client.post("/api/discovery/trigger?namespace=crypto-testbed&environment=api-test-env&persist=true")
    assert resp.status_code == 200
    report_data = resp.json()
    assert report_data["environment"] == "api-test-env"
    assert report_data["discovered_count"] > 0

    # 2. List inventory
    resp_list = client.get("/api/inventory/services")
    assert resp_list.status_code == 200
    inventory_items = resp_list.json()
    assert len(inventory_items) > 0

    # 3. Get single service details
    service_id = inventory_items[0]["id"]
    resp_single = client.get(f"/api/inventory/services/{service_id}")
    assert resp_single.status_code == 200
    single_item = resp_single.json()
    assert single_item["id"] == service_id
    assert "crypto_profile" in single_item
    assert "downstream_targets" in single_item
