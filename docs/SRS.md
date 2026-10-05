# Software Requirements Specification (SRS)
## Crypto-Agility Orchestrator

### 1. Introduction
The **Crypto-Agility Orchestrator** is a university research prototype designed to investigate dependency-aware, closed-loop cryptographic and TLS migration across interconnected microservices.

### 2. Purpose & Scope
This system orchestrates migration transitions (e.g., legacy cipher suites to hybrid/PQC-ready cryptographic capabilities) across service dependency graphs, validating safety, monitoring telemetry, and executing rollbacks on regression.

### 3. Requirements Classification
- **FR-001 (Health & System Status)**: The system shall expose a `/health` endpoint reporting overall status and database connectivity.
- **FR-002 (Configuration Management)**: The system shall load settings via environment variables with strict validation.
- **FR-003 (System of Record)**: The system shall persist state in PostgreSQL using SQLAlchemy ORM.
- **NFR-001 (Maintainability & Modularity)**: The backend shall be structured as a clean modular monolith.
- **NFR-002 (Reliability & Testability)**: All core components shall be testable via pytest.
