# Dependency Graph & Visualization Specification

## 1. Overview
The Dependency Graph subsystem models the inter-service communication topology as a directed graph using **NetworkX**.

## 2. Graph Direction & Conventions
A directed edge:
```text
Service A ──> Service B
```
means **Service A depends on Service B** (A makes outgoing calls to B).

### Graph Theoretical Concepts:
- **Successors / Descendants of A**: Services that A depends on (downstream dependencies).
- **Predecessors / Ancestors of B**: Services that call B (upstream callers). If B suffers a cryptographic handshake failure or outage, its ancestors are the set of impacted services.
- **Leaf Services**: Nodes with zero out-degree ($d_{out} = 0$). In cryptographic migrations, leaf services must be migrated first before their upstream callers can safely enforce strict modern/PQC TLS versions.

## 3. NetworkX Analysis Capabilities
- **Cycle Detection**: Detects circular dependencies using `nx.simple_cycles`. Non-DAG topologies are surfaced with specific cycle paths rather than causing infinite loops.
- **Topological Ordering**: Computes valid linear progression sequences when the graph is a DAG.
- **Impact Analysis**: Given a target service, computes both direct callers and transitive ancestor chains.
- **Migration Candidate Identification**: Identifies all services whose downstream dependencies are already hybrid/migrated or empty, ready for the next migration step.

## 4. REST Endpoints
| Endpoint | Method | Description |
| :--- | :--- | :--- |
| `/api/graph` | GET | Full report: node count, edge count, cycle detection, topological sort, migration candidates, and Cytoscape elements. |
| `/api/graph/cytoscape` | GET | Formatted Cytoscape.js nodes and edges. |
| `/api/graph/impact/{service_id}` | GET | Returns direct dependents, transitive ancestors, direct dependencies, and descendants. |

## 5. Frontend Visualization (Cytoscape.js)
The React + Vite frontend renders an interactive graph canvas:
- Nodes color-coded by cryptographic profile (`LEGACY`: Red, `HYBRID_CAPABLE`: Amber, `MIGRATED`: Emerald).
- Interactive selection showing service details, criticality, and impact analysis in a dedicated side panel.
