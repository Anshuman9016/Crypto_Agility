# Crypto-Agility Orchestrator

University research prototype for dependency-aware closed-loop cryptographic and TLS migration across microservices.

---

## Milestone 1: Foundation

### Prerequisites
- Python 3.11+
- (Optional) Docker & Docker Compose

### Local Development Setup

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
   PYTHONPATH=src pytest
   ```

4. **Start the API Server**:
   ```bash
   PYTHONPATH=src uvicorn crypto_agility.main:app --host 0.0.0.0 --port 8000 --reload
   ```

5. **Verify Endpoint**:
   ```bash
   curl http://localhost:8000/health
   ```
   Or visit Swagger UI at `http://localhost:8000/docs`.

---

### Running with Docker Compose

To spin up both PostgreSQL and the API service:

```bash
docker compose up --build
```
