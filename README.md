# Crypto-Agility Orchestrator

University research prototype for dependency-aware closed-loop cryptographic and TLS migration across microservices.

---

## Architecture & Topology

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

---

## Local Development Setup

1. **Clone & Setup Virtual Environment**:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Environment Configuration**:
   ```bash
   cp .env.example .env
   ```

3. **Run Tests**:
   ```bash
   PYTHONPATH=.:src pytest
   ```

4. **Start the Control Plane API**:
   ```bash
   PYTHONPATH=src uvicorn crypto_agility.main:app --host 0.0.0.0 --port 8000 --reload
   ```

---

## Workload Testbed Deployment

Each workload microservice exposes `/health`, `/api`, and `/metrics`.

### Option A: Kubernetes Cluster (Minikube / K3s / K3d / Kind)
Deploy all workloads into the isolated `crypto-testbed` namespace:
```bash
kubectl apply -f testbed/k8s/
```

Verify status:
```bash
kubectl get pods -n crypto-testbed
```

### Option B: Local Docker Compose
```bash
docker compose up -d
```
