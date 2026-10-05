# M6 — Compatibility Engine & Migration State Machine

## Overview

M6 introduces two standalone, fully deterministic modules that form the safety backbone of the orchestration pipeline:

1. **Compatibility Engine** (`compatibility.py`) — evaluates cryptographic interoperability between service pairs and validates proposed migrations.
2. **Migration State Machine** (`state_machine.py`) — governs lifecycle transitions for each service under migration, persisting an audit trail in `StateTransitionHistory`.

---

## Compatibility Engine

### Module: `crypto_agility.compatibility`

### Capability Model

Three discrete capability levels exist:

| Capability | TLS Versions | Cipher Suites |
|---|---|---|
| `LEGACY` | TLS 1.2 only | Classic (RSA, ECDHE) |
| `HYBRID_CAPABLE` | TLS 1.2 + TLS 1.3 | Classic + PQC hybrid |
| `MIGRATED` | TLS 1.3 strict | PQC-ready only |

### Compatibility Matrix (deterministic)

| Client (Source) | Server (Target) | Compatible? | Reason |
|---|---|---|---|
| LEGACY | LEGACY | ✅ | Same protocol |
| LEGACY | HYBRID_CAPABLE | ✅ | Server accepts TLS 1.2 fallback |
| LEGACY | MIGRATED | ❌ | Server requires strict TLS 1.3; handshake fails |
| HYBRID_CAPABLE | LEGACY | ✅ ⚠️ | Falls back to TLS 1.2 (warning issued) |
| HYBRID_CAPABLE | HYBRID_CAPABLE | ✅ | Negotiates highest common version |
| HYBRID_CAPABLE | MIGRATED | ✅ | Client supports TLS 1.3 |
| MIGRATED | LEGACY | ❌ | Client requires strict TLS 1.3; server too old |
| MIGRATED | HYBRID_CAPABLE | ✅ | Server accepts TLS 1.3 |
| MIGRATED | MIGRATED | ✅ | Full PQC mode |

### API

```python
from crypto_agility.compatibility import compatibility_engine

# Point-to-point evaluation
result = compatibility_engine.evaluate_pair(
    source_name="frontend",
    source_capability="LEGACY",
    target_name="payment-api",
    target_capability="MIGRATED",
)
# result.compatible  → False
# result.blockers    → ["Client enforces TLS 1.2 max..."]
# result.recommended_action → "Upgrade upstream client 'frontend' to HYBRID_CAPABLE..."

# Full migration safety check
safety = compatibility_engine.validate_proposed_migration(
    service_name="payment-api",
    current_capability="LEGACY",
    proposed_capability="MIGRATED",
    upstream_callers=[{"name": "frontend", "crypto_profile": "LEGACY"}],
    downstream_targets=[{"name": "postgres-proxy", "crypto_profile": "LEGACY"}],
)
# safety.is_safe → False
# safety.blockers → ["Upstream Caller Conflict: ...", "Downstream Dependency Conflict: ..."]
```

### Result Schemas

#### `CompatibilityEvaluation`
| Field | Type | Description |
|---|---|---|
| `source_service` | str | Name of the client/caller |
| `target_service` | str | Name of the server/dependency |
| `source_capability` | str | Normalised capability of client |
| `target_capability` | str | Normalised capability of server |
| `compatible` | bool | Whether the pair can communicate |
| `blockers` | List[str] | Human-readable incompatibility reasons |
| `warnings` | List[str] | Non-blocking advisories (e.g. TLS fallback) |
| `recommended_action` | str | Remediation suggestion (only on incompatible) |

#### `MigrationSafetyCheck`
| Field | Type | Description |
|---|---|---|
| `target_service` | str | Service being migrated |
| `current_capability` | str | Current crypto profile |
| `proposed_capability` | str | Requested new profile |
| `is_safe` | bool | Overall migration safety verdict |
| `blockers` | List[str] | All hard blockers across upstreams + downstreams |
| `warnings` | List[str] | Aggregate advisories |
| `evaluations` | List[CompatibilityEvaluation] | Per-pair detailed results |

### Rules

1. **LEGACY client → MIGRATED server**: Hard blocker — `SSL: UNSUPPORTED_PROTOCOL` would occur.
2. **MIGRATED client → LEGACY server**: Hard blocker — server cannot satisfy TLS 1.3 requirement.
3. **HYBRID_CAPABLE → LEGACY**: Compatible, but warns about TLS 1.2 fallback.
4. **LEGACY → MIGRATED direct leap**: Advisory warning — recommends an intermediate `HYBRID_CAPABLE` phase.
5. All rules produce human-readable, actionable messages.
6. Unknown capability strings return an incompatible result with an explicit "Unknown capability pair" blocker.

### REST Endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/compatibility/evaluate-pair` | Point-to-point evaluation |
| `POST` | `/api/compatibility/validate-service/{service_id}` | Full migration safety check against live DB graph |

---

## Migration State Machine

### Module: `crypto_agility.state_machine`

### States

| State | Meaning |
|---|---|
| `DISCOVERED` | Detected in the cluster/testbed |
| `PLANNED` | Included in a migration plan |
| `VALIDATING` | Pre-migration compatibility & safety checks running |
| `MIGRATING` | TLS/cipher configuration actively being applied |
| `MONITORING` | Post-migration telemetry observation window |
| `COMPLETED` | Verified healthy; migration successful |
| `BLOCKED` | Validation returned incompatibility blockers |
| `FAILED` | Migration failed or telemetry showed regression |
| `ROLLBACK_PENDING` | Failure detected; awaiting rollback initiation |
| `ROLLING_BACK` | Restoring previous capability profile |
| `ROLLED_BACK` | Restoration verified; previous state active |

### Transition Table

```
DISCOVERED      → PLANNED, VALIDATING
PLANNED         → VALIDATING, BLOCKED, DISCOVERED
VALIDATING      → MIGRATING, BLOCKED, FAILED, PLANNED
MIGRATING       → MONITORING, FAILED, ROLLBACK_PENDING
MONITORING      → COMPLETED, FAILED, ROLLBACK_PENDING
COMPLETED       → PLANNED, VALIDATING, DISCOVERED      (re-plan next phase)
BLOCKED         → VALIDATING, PLANNED, DISCOVERED      (recovery after upstream fix)
FAILED          → ROLLBACK_PENDING, ROLLING_BACK, DISCOVERED
ROLLBACK_PENDING → ROLLING_BACK, FAILED
ROLLING_BACK    → ROLLED_BACK, FAILED
ROLLED_BACK     → DISCOVERED, PLANNED, VALIDATING      (back into planning pool)
```

### Usage

```python
from crypto_agility.state_machine import state_machine, InvalidStateTransitionError

# Valid transition
new_state = state_machine.transition("DISCOVERED", "PLANNED", reason="Initial plan assigned")
# new_state → MigrationState.PLANNED

# Check without raising
ok = state_machine.can_transition("PLANNED", "MONITORING")
# ok → False

# Invalid transition — raises
try:
    state_machine.transition("DISCOVERED", "COMPLETED")
except InvalidStateTransitionError as e:
    print(e)  # "Invalid state transition: Cannot move from 'DISCOVERED' to 'COMPLETED'. Allowed: [...]"
```

### Persistence

Every successful transition must be written to `StateTransitionHistory`:

```python
svc.migration_state = new_state.value
db.add(StateTransitionHistory(
    service_id=svc.id,
    from_state=previous_state,
    to_state=new_state.value,
    reason=req.reason,
))
db.commit()
```

The REST endpoint `POST /api/services/{service_id}/transition` handles this atomically.

### REST Endpoint

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/services/{service_id}/transition` | Transition service migration state with persistence |

Request body:
```json
{
  "target_state": "PLANNED",
  "reason": "Assigned to migration wave 1"
}
```

Response:
```json
{
  "service_id": "...",
  "service_name": "payment-api",
  "previous_state": "DISCOVERED",
  "current_state": "PLANNED",
  "success": true,
  "reason": "Assigned to migration wave 1",
  "timestamp": "2026-10-05T..."
}
```

---

## Test Coverage (M6)

### `tests/test_m6_compatibility_engine.py` — 93 tests
- All 7 compatible pair combinations (parametrised)
- Both incompatible pairs with human-readable blocker assertion
- Case-insensitive / whitespace-stripped capability resolution
- Unknown capability defensive path
- Migration safety validation: safe paths, upstream blockers, downstream blockers
- Multiple-blocker accumulation
- Direct LEGACY→MIGRATED leap warning
- Module singleton, Pydantic model serialization, `CryptoCapability` enum

### `tests/test_m6_state_machine.py` — 62 tests
- All 11 enum states exist and are in the transition table
- Valid transitions (parametrised, 20 cases)
- Invalid transitions (parametrised, 14 cases) — must raise `InvalidStateTransitionError`
- Error message content (states, allowed targets, reason field)
- Full rollback chain (MIGRATING→ROLLBACK_PENDING→ROLLING_BACK→ROLLED_BACK)
- Full happy-path lifecycle (DISCOVERED→COMPLETED, 5 hops)
- `can_transition` boolean API
- `StateTransitionRecord` Pydantic schema
- Module-level singleton
- State persistence via SQLite in-memory test DB (SQLAlchemy ORM round-trip)
- Invalid transition guard — state is not mutated on error
