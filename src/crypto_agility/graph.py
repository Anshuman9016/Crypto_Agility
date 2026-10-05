"""
Dependency Graph Engine utilizing NetworkX.

Conventions:
A directed edge A -> B indicates that Service A depends on Service B (A calls B).
- Predecessors of B (Ancestors): Services that depend on B (upstream callers that will break if B breaks).
- Successors of A (Descendants): Services that A depends upon (downstream targets).
"""

import logging
from typing import Dict, List, Any, Optional, Set, Tuple
import networkx as nx
from pydantic import BaseModel, Field

from sqlalchemy.orm import Session
from crypto_agility.models import Service, Dependency

logger = logging.getLogger(__name__)


class CytoscapeNodeData(BaseModel):
    id: str
    name: str
    crypto_profile: str
    migration_state: str
    criticality: str
    tls_enabled: bool
    namespace: str
    in_degree: int  # number of upstream dependents
    out_degree: int  # number of downstream targets


class CytoscapeNode(BaseModel):
    data: CytoscapeNodeData


class CytoscapeEdgeData(BaseModel):
    id: str
    source: str
    target: str
    protocol: str = "HTTP"
    is_tls: bool = False


class CytoscapeEdge(BaseModel):
    data: CytoscapeEdgeData


class CytoscapeGraphElements(BaseModel):
    nodes: List[CytoscapeNode]
    edges: List[CytoscapeEdge]


class GraphAnalysisReport(BaseModel):
    node_count: int
    edge_count: int
    is_dag: bool
    has_cycles: bool
    cycles: List[List[str]] = Field(default_factory=list)
    topological_sort: Optional[List[str]] = None
    migration_candidates: List[str] = Field(
        default_factory=list,
        description="Services with zero unmigrated downstream dependencies (ready to migrate first)",
    )
    elements: CytoscapeGraphElements


class ServiceImpactAnalysis(BaseModel):
    service_id: str
    service_name: str
    crypto_profile: str
    direct_dependents: List[str] = Field(
        default_factory=list, description="Services directly calling this service"
    )
    all_ancestors: List[str] = Field(
        default_factory=list,
        description="All transitive upstream services affected if this service fails",
    )
    direct_dependencies: List[str] = Field(
        default_factory=list, description="Services this service directly calls"
    )
    all_descendants: List[str] = Field(
        default_factory=list, description="All transitive downstream dependencies"
    )


class DependencyGraphEngine:
    """NetworkX-backed dependency graph analysis for cryptographic orchestration."""

    def build_graph_from_db(self, db: Session, environment_name: Optional[str] = None) -> nx.DiGraph:
        """
        Builds a NetworkX DiGraph from the database records.
        Edge: A -> B means A depends on B.
        """
        G = nx.DiGraph()

        services = db.query(Service).all()
        for svc in services:
            G.add_node(
                svc.id,
                id=svc.id,
                name=svc.name,
                namespace=svc.namespace,
                crypto_profile=svc.crypto_profile,
                migration_state=svc.migration_state,
                criticality=svc.criticality,
                tls_enabled=svc.tls_enabled,
            )

        dependencies = db.query(Dependency).all()
        for dep in dependencies:
            if G.has_node(dep.source_service_id) and G.has_node(dep.target_service_id):
                G.add_edge(
                    dep.source_service_id,
                    dep.target_service_id,
                    id=dep.id,
                    protocol=dep.protocol,
                    is_tls=dep.is_tls,
                )

        return G

    def build_graph_from_dict(
        self, nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]]
    ) -> nx.DiGraph:
        """Helper to build DiGraph from in-memory dictionary data."""
        G = nx.DiGraph()
        for n in nodes:
            G.add_node(n["id"], **n)
        for e in edges:
            G.add_edge(e["source"], e["target"], **e)
        return G

    def detect_cycles(self, G: nx.DiGraph) -> List[List[str]]:
        """Returns all simple cycles in the graph."""
        try:
            return list(nx.simple_cycles(G))
        except Exception as exc:
            logger.warning(f"Error computing cycles: {exc}")
            return []

    def get_ancestors(self, G: nx.DiGraph, service_id: str) -> Set[str]:
        """
        Returns all upstream callers (services that transitively depend on service_id).
        In A -> B, A is an ancestor of B.
        """
        if not G.has_node(service_id):
            return set()
        return nx.ancestors(G, service_id)

    def get_descendants(self, G: nx.DiGraph, service_id: str) -> Set[str]:
        """
        Returns all downstream dependencies (services that service_id depends upon).
        In A -> B, B is a descendant of A.
        """
        if not G.has_node(service_id):
            return set()
        return nx.descendants(G, service_id)

    def find_migration_candidates(self, G: nx.DiGraph) -> List[str]:
        """
        Finds services ready to be migrated.
        In a bottom-up cryptographic migration, leaf services (out-degree = 0 or all descendants already migrated)
        should be migrated first.
        """
        candidates = []
        for node_id, data in G.nodes(data=True):
            if data.get("migration_state") in ["COMPLETED", "MIGRATED"]:
                continue

            # Check if all downstream successors are migrated
            successors = list(G.successors(node_id))
            if not successors:
                # Leaf service (e.g. service-b, service-c)
                candidates.append(data.get("name", node_id))
            else:
                all_downstream_ready = all(
                    G.nodes[s].get("crypto_profile") in ["HYBRID_CAPABLE", "MIGRATED"]
                    or G.nodes[s].get("migration_state") == "COMPLETED"
                    for s in successors
                )
                if all_downstream_ready:
                    candidates.append(data.get("name", node_id))

        return candidates

    def analyze_service_impact(self, G: nx.DiGraph, service_id: str) -> ServiceImpactAnalysis:
        """Calculates upstream impact and downstream dependencies for a given service."""
        if not G.has_node(service_id):
            # Try finding by name
            matched = [nid for nid, d in G.nodes(data=True) if d.get("name") == service_id]
            if matched:
                service_id = matched[0]
            else:
                raise ValueError(f"Service '{service_id}' not found in dependency graph.")

        node_data = G.nodes[service_id]
        direct_dependents = [G.nodes[p].get("name", p) for p in G.predecessors(service_id)]
        all_ancestors = [G.nodes[a].get("name", a) for a in nx.ancestors(G, service_id)]

        direct_dependencies = [G.nodes[s].get("name", s) for s in G.successors(service_id)]
        all_descendants = [G.nodes[d].get("name", d) for d in nx.descendants(G, service_id)]

        return ServiceImpactAnalysis(
            service_id=service_id,
            service_name=node_data.get("name", service_id),
            crypto_profile=node_data.get("crypto_profile", "UNKNOWN"),
            direct_dependents=direct_dependents,
            all_ancestors=all_ancestors,
            direct_dependencies=direct_dependencies,
            all_descendants=all_descendants,
        )

    def export_cytoscape(self, G: nx.DiGraph) -> CytoscapeGraphElements:
        """Converts NetworkX graph into Cytoscape.js compatible JSON format."""
        nodes: List[CytoscapeNode] = []
        edges: List[CytoscapeEdge] = []

        for node_id, data in G.nodes(data=True):
            nodes.append(
                CytoscapeNode(
                    data=CytoscapeNodeData(
                        id=str(node_id),
                        name=data.get("name", str(node_id)),
                        crypto_profile=data.get("crypto_profile", "LEGACY"),
                        migration_state=data.get("migration_state", "DISCOVERED"),
                        criticality=data.get("criticality", "MEDIUM"),
                        tls_enabled=data.get("tls_enabled", False),
                        namespace=data.get("namespace", "crypto-testbed"),
                        in_degree=G.in_degree(node_id),
                        out_degree=G.out_degree(node_id),
                    )
                )
            )

        for u, v, data in G.edges(data=True):
            edge_id = data.get("id", f"{u}->{v}")
            edges.append(
                CytoscapeEdge(
                    data=CytoscapeEdgeData(
                        id=str(edge_id),
                        source=str(u),
                        target=str(v),
                        protocol=data.get("protocol", "HTTP"),
                        is_tls=data.get("is_tls", False),
                    )
                )
            )

        return CytoscapeGraphElements(nodes=nodes, edges=edges)

    def generate_full_report(self, G: nx.DiGraph) -> GraphAnalysisReport:
        """Performs complete topological and graph-theoretic analysis."""
        is_dag = nx.is_directed_acyclic_graph(G)
        raw_cycles = self.detect_cycles(G)
        cycles = [
            [G.nodes[nid].get("name", nid) for nid in cycle] for cycle in raw_cycles
        ]

        topo_sort = None
        if is_dag and len(G.nodes) > 0:
            try:
                topo_sort = [G.nodes[n].get("name", n) for n in nx.topological_sort(G)]
            except Exception:
                topo_sort = None

        migration_candidates = self.find_migration_candidates(G)
        cytoscape_elements = self.export_cytoscape(G)

        return GraphAnalysisReport(
            node_count=G.number_of_nodes(),
            edge_count=G.number_of_edges(),
            is_dag=is_dag,
            has_cycles=len(cycles) > 0,
            cycles=cycles,
            topological_sort=topo_sort,
            migration_candidates=migration_candidates,
            elements=cytoscape_elements,
        )


graph_engine = DependencyGraphEngine()
