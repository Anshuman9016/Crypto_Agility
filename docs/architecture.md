# Architecture Overview
## Crypto-Agility Orchestrator

```text
React Frontend (Cytoscape.js)
      │ REST / JSON (FastAPI)
      ▼
FastAPI Control Plane (Modular Monolith)
      │
      ├── Discovery & Inventory
      ├── Dependency Graph (NetworkX)
      ├── Compatibility Engine & Safety Policy
      ├── Planners (Manual, Heuristic, RL)
      ├── Kubernetes Executor
      ├── Telemetry (Prometheus)
      └── Rollback & Closed-Loop Controller
      │
 PostgreSQL / Kubernetes API / Prometheus
```

### Module Boundaries (M1 Foundation)
- `crypto_agility.config`: Centralized Pydantic Settings configuration.
- `crypto_agility.database`: SQLAlchemy engine, session management, and connection health checking.
- `crypto_agility.schemas`: Pydantic models for API request/response validation.
- `crypto_agility.main`: FastAPI application initialization and routing.
