import pytest
import networkx as nx
from crypto_agility.graph import graph_engine, GraphAnalysisReport, ServiceImpactAnalysis
from crypto_agility.discovery import discovery_engine
from crypto_agility.inventory import inventory_service


def test_networkx_graph_building_from_dict():
    """Verify directed graph building and topological direction."""
    # client -> service-a -> (service-b, service-c)
    nodes = [
        {"id": "client", "name": "client", "crypto_profile": "LEGACY", "migration_state": "DISCOVERED"},
        {"id": "service-a", "name": "service-a", "crypto_profile": "LEGACY", "migration_state": "DISCOVERED"},
        {"id": "service-b", "name": "service-b", "crypto_profile": "LEGACY", "migration_state": "DISCOVERED"},
        {"id": "service-c", "name": "service-c", "crypto_profile": "LEGACY", "migration_state": "DISCOVERED"},
    ]
    edges = [
        {"source": "client", "target": "service-a"},
        {"source": "service-a", "target": "service-b"},
        {"source": "service-a", "target": "service-c"},
    ]

    G = graph_engine.build_graph_from_dict(nodes, edges)

    assert G.number_of_nodes() == 4
    assert G.number_of_edges() == 3
    assert nx.is_directed_acyclic_graph(G)

    # In A -> B, A is ancestor of B
    ancestors_b = graph_engine.get_ancestors(G, "service-b")
    assert "service-a" in ancestors_b
    assert "client" in ancestors_b

    # Descendants of client
    descendants_client = graph_engine.get_descendants(G, "client")
    assert "service-a" in descendants_client
    assert "service-b" in descendants_client
    assert "service-c" in descendants_client


def test_cycle_detection_in_graph():
    """Verify cycle detection correctly flags circular dependencies rather than silently hanging."""
    nodes = [
        {"id": "s1", "name": "s1"},
        {"id": "s2", "name": "s2"},
        {"id": "s3", "name": "s3"},
    ]
    # Create cycle: s1 -> s2 -> s3 -> s1
    edges = [
        {"source": "s1", "target": "s2"},
        {"source": "s2", "target": "s3"},
        {"source": "s3", "target": "s1"},
    ]
    G = graph_engine.build_graph_from_dict(nodes, edges)

    assert not nx.is_directed_acyclic_graph(G)
    cycles = graph_engine.detect_cycles(G)
    assert len(cycles) == 1
    assert set(cycles[0]) == {"s1", "s2", "s3"}

    report = graph_engine.generate_full_report(G)
    assert report.has_cycles is True
    assert report.is_dag is False
    assert report.topological_sort is None


def test_migration_candidate_selection():
    """Verify leaf nodes without unmigrated downstream dependencies are prioritized."""
    nodes = [
        {"id": "client", "name": "client", "crypto_profile": "LEGACY", "migration_state": "DISCOVERED"},
        {"id": "service-a", "name": "service-a", "crypto_profile": "LEGACY", "migration_state": "DISCOVERED"},
        {"id": "service-b", "name": "service-b", "crypto_profile": "LEGACY", "migration_state": "DISCOVERED"},
        {"id": "service-c", "name": "service-c", "crypto_profile": "LEGACY", "migration_state": "DISCOVERED"},
    ]
    edges = [
        {"source": "client", "target": "service-a"},
        {"source": "service-a", "target": "service-b"},
        {"source": "service-a", "target": "service-c"},
    ]
    G = graph_engine.build_graph_from_dict(nodes, edges)

    candidates = graph_engine.find_migration_candidates(G)
    # Leaf services should be candidates first
    assert "service-b" in candidates
    assert "service-c" in candidates
    assert "service-a" not in candidates  # service-a cannot migrate until b & c are migrated


def test_service_impact_analysis():
    """Verify impact analysis provides direct and transitive callers."""
    nodes = [
        {"id": "client", "name": "client", "crypto_profile": "LEGACY"},
        {"id": "service-a", "name": "service-a", "crypto_profile": "LEGACY"},
        {"id": "service-b", "name": "service-b", "crypto_profile": "LEGACY"},
    ]
    edges = [
        {"source": "client", "target": "service-a"},
        {"source": "service-a", "target": "service-b"},
    ]
    G = graph_engine.build_graph_from_dict(nodes, edges)

    impact = graph_engine.analyze_service_impact(G, "service-b")
    assert impact.service_name == "service-b"
    assert "service-a" in impact.direct_dependents
    assert "client" in impact.all_ancestors
    assert len(impact.direct_dependencies) == 0


def test_graph_api_endpoints(client, test_db_session):
    """Verify graph analysis and Cytoscape export REST endpoints."""
    # Seed database via discovery
    report = discovery_engine.discover_all(namespace="crypto-testbed", environment_name="api-graph-test")
    inventory_service.sync_discovery_report(test_db_session, report)

    # 1. Full Graph Report
    resp = client.get("/api/graph")
    assert resp.status_code == 200
    data = resp.json()
    assert data["node_count"] >= 3
    assert data["edge_count"] >= 2
    assert "elements" in data
    assert "nodes" in data["elements"]
    assert "edges" in data["elements"]

    # 2. Cytoscape elements endpoint
    resp_cy = client.get("/api/graph/cytoscape")
    assert resp_cy.status_code == 200
    cy_data = resp_cy.json()
    assert len(cy_data["nodes"]) >= 3

    # 3. Impact analysis endpoint
    service_id = cy_data["nodes"][0]["data"]["id"]
    resp_imp = client.get(f"/api/graph/impact/{service_id}")
    assert resp_imp.status_code == 200
    imp_data = resp_imp.json()
    assert "all_ancestors" in imp_data
    assert "all_descendants" in imp_data
