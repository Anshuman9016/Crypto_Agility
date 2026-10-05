# Programming Concepts Demonstrated

This prototype intentionally demonstrates clean software engineering principles:

1. **Separation of Concerns**:
   - `config.py`: Configuration loading and parsing only.
   - `database.py`: Database connection and session lifecycle management.
   - `schemas.py`: Data serialization contracts.
   - `main.py`: Route coordination and lifespan lifecycle.

2. **Dependency Injection**:
   - `get_db()` generator provides scoped SQLAlchemy sessions to route handlers and tests without global tight coupling.

3. **Validation & Type Safety**:
   - Pydantic models validate runtime inputs, environment variables, and outgoing payloads with Python type hints.

4. **Adapter & Isolation Pattern in Testing**:
   - Testing isolates database interactions using in-memory SQLite and FastAPI dependency overrides (`dependency_overrides[get_db]`), preserving test speed and isolation.
