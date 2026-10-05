# Discovery & Inventory Specification

## 1. Overview
The Discovery & Inventory subsystem inspects target environments (Kubernetes clusters, live network probes, and testbed environments), normalizes cryptographic metadata, and persists the current state of record in PostgreSQL.

## 2. Discovery Sources
1. **Kubernetes API (`kubernetes` Python client)**:
   - Scans Deployments and Services within a target namespace (default `crypto-testbed`).
   - Extracts container ports, environment variables (`CRYPTO_PROFILE`, `DOWNSTREAM_URLS`), and metadata labels.
2. **Network & TLS Probing (`ssl` / socket probing)**:
   - Connects to exposed endpoints to verify negotiated TLS protocol version, cipher suites, and certificate subject/issuer without ever storing or extracting private keys.
3. **Testbed Default Definition Fallback**:
   - Ensures local simulation and test environments function deterministically even without an active live cluster.

## 3. Data Normalization Contract (Pydantic)
All discovery probes produce validated `DiscoveredServiceSchema` and `CryptoObservationSchema` models before persistence:
- Strips sensitive material.
- Enforces uppercase profile naming (`LEGACY`, `HYBRID_CAPABLE`, `MIGRATED`).
- Formats downstream dependency targets into standardized target strings.

## 4. REST API Endpoints
| Method | Route | Description |
| :--- | :--- | :--- |
| `POST` | `/api/discovery/trigger?namespace=crypto-testbed&environment=local-k8s&persist=true` | Triggers a discovery scan and syncs into DB |
| `GET` | `/api/inventory/services` | Lists all discovered inventory services and dependencies |
| `GET` | `/api/inventory/services/{service_id}` | Retrieves full inventory details for a specific service |

## 5. PostgreSQL Schema Entities
- `environments`: Environment metadata and namespace.
- `services`: Service name, workload type, crypto profile, migration state, criticality.
- `service_endpoints`: Ports, protocols, paths.
- `crypto_observations`: Negotiated TLS version, cipher suite, key exchange, PQC status.
- `dependencies`: Directed dependency links (`source_service_id` -> `target_service_id`).
