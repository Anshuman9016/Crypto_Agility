# Approved Libraries & Rationale

| Library / Tool | Role in Prototype | Approved Justification |
| :--- | :--- | :--- |
| **FastAPI** | REST API Control Plane | High performance, automatic OpenAPI documentation, clean dependency injection. |
| **Pydantic / Pydantic-Settings** | Configuration & Serialization | Strict type validation, environment parsing, preventing invalid runtime states. |
| **SQLAlchemy (v2)** | Database ORM & Engine | Industry standard Python ORM for PostgreSQL abstraction. |
| **psycopg (v3)** | PostgreSQL DBAPI Driver | Modern, high-performance PostgreSQL driver for Python. |
| **pytest & pytest-asyncio** | Test Framework | Automated testing for unit and integration validation. |
| **httpx** | HTTP & Test Client | Modern HTTP client used by FastAPI `TestClient` for API testing. |
| **Uvicorn** | ASGI Web Server | Lightweight ASGI server running the FastAPI application. |
