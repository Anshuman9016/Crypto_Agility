# Microservice Testbed Specification & Topology

## 1. Testbed Overview
The testbed provides a realistic multi-service interconnected environment deployed in a dedicated Kubernetes namespace (`crypto-testbed`) or locally via Docker Compose.

## 2. Dependency Topology
The prototype implements a 4-service directional dependency graph:

```text
       ┌──────────────┐
       │client-service│
       └──────┬───────┘
              │ calls /api
              ▼
       ┌──────────────┐
       │  service-a   │
       └───┬──────┬───┘
           │      │
calls /api │      │ calls /api
           ▼      ▼
    ┌──────────┐ ┌──────────┐
    │service-b │ │service-c │
    └──────────┘ └──────────┘
```

### Dependency Rules:
1. `client-service` depends on `service-a`.
2. `service-a` depends on both `service-b` and `service-c`.
3. `service-b` and `service-c` are leaf services with no downstream dependencies.

## 3. Endpoints Contract
Every workload service strictly exposes the following endpoints on port `8080`:

| Endpoint | Method | Purpose | Response |
| :--- | :--- | :--- | :--- |
| `/health` | GET | Operational liveness & readiness check | `{"status": "healthy", "service": "...", "timestamp": ...}` |
| `/metrics` | GET | Prometheus telemetry (counters, latencies) | Text exposition format (`http_requests_total`, `http_request_duration_seconds`) |
| `/api` | GET | Main chained workload execution | Aggregates local response + array of downstream call results |

## 4. Kubernetes Manifests
The manifests are located in `testbed/k8s/`:
- `00-namespace.yaml`: Creates `crypto-testbed` namespace.
- `01-service-b.yaml`: Deployment & Service for `service-b`.
- `02-service-c.yaml`: Deployment & Service for `service-c`.
- `03-service-a.yaml`: Deployment & Service for `service-a` (with downstream URLs set).
- `04-client-service.yaml`: Deployment & Service for `client-service` (with downstream URLs set).

## 5. Deployment Instructions
### In Kubernetes / Minikube / K3d:
```bash
# 1. Apply namespace and workloads
kubectl apply -f testbed/k8s/

# 2. Verify pods are running
kubectl get pods -n crypto-testbed

# 3. Test service-to-service call via port-forward
kubectl port-forward svc/client-service 8084:8080 -n crypto-testbed
curl http://localhost:8084/api
```

### In Local Docker Compose:
```bash
docker compose up -d service-b service-c service-a client-service
curl http://localhost:8084/api
```
