"""
M6 Unit Tests — Migration State Machine
=========================================

Tests cover:
  1. All 11 migration states exist as enum members
  2. Valid transitions are accepted
  3. Invalid transitions are rejected with InvalidStateTransitionError
  4. Terminal state protection (COMPLETED, ROLLED_BACK must reject arbitrary jumps)
  5. Rollback chain: MIGRATING -> ROLLBACK_PENDING -> ROLLING_BACK -> ROLLED_BACK
  6. Happy path: full lifecycle DISCOVERED -> COMPLETED
  7. can_transition returns correct booleans without raising
  8. StateTransitionHistory model schema (persistence layer)
  9. Module-level singleton works
  10. API-layer integration: state persistence via service model
"""

import pytest
import datetime
from crypto_agility.state_machine import (
    MigrationState,
    MigrationStateMachine,
    InvalidStateTransitionError,
    StateTransitionRecord,
    state_machine,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def sm() -> MigrationStateMachine:
    """Fresh state machine class reference per test."""
    return MigrationStateMachine


# ---------------------------------------------------------------------------
# 1. All 11 states exist
# ---------------------------------------------------------------------------


class TestMigrationStateEnum:
    EXPECTED_STATES = [
        "DISCOVERED",
        "PLANNED",
        "VALIDATING",
        "MIGRATING",
        "MONITORING",
        "COMPLETED",
        "FAILED",
        "BLOCKED",
        "ROLLBACK_PENDING",
        "ROLLING_BACK",
        "ROLLED_BACK",
    ]

    @pytest.mark.parametrize("state_name", EXPECTED_STATES)
    def test_state_exists_in_enum(self, state_name):
        state = MigrationState(state_name)
        assert state.value == state_name

    def test_total_state_count_is_11(self):
        assert len(MigrationState) == 11

    def test_all_states_in_transition_table(self):
        """Every enum state must appear as a key in VALID_TRANSITIONS."""
        for state in MigrationState:
            assert state in MigrationStateMachine.VALID_TRANSITIONS, (
                f"State '{state.value}' missing from VALID_TRANSITIONS table"
            )


# ---------------------------------------------------------------------------
# 2. Valid transitions
# ---------------------------------------------------------------------------


class TestValidTransitions:
    """Known-valid transitions must succeed without exceptions."""

    VALID_CASES = [
        # Normal forward path
        ("DISCOVERED", "PLANNED"),
        ("DISCOVERED", "VALIDATING"),
        ("PLANNED", "VALIDATING"),
        ("VALIDATING", "MIGRATING"),
        ("MIGRATING", "MONITORING"),
        ("MONITORING", "COMPLETED"),
        # Rollback chain
        ("MIGRATING", "ROLLBACK_PENDING"),
        ("MONITORING", "ROLLBACK_PENDING"),
        ("ROLLBACK_PENDING", "ROLLING_BACK"),
        ("ROLLING_BACK", "ROLLED_BACK"),
        # Failure paths
        ("VALIDATING", "BLOCKED"),
        ("PLANNED", "BLOCKED"),
        ("MIGRATING", "FAILED"),
        ("MONITORING", "FAILED"),
        ("FAILED", "ROLLBACK_PENDING"),
        # Recovery / re-plan paths
        ("BLOCKED", "VALIDATING"),
        ("BLOCKED", "PLANNED"),
        ("ROLLED_BACK", "DISCOVERED"),
        ("ROLLED_BACK", "PLANNED"),
        ("COMPLETED", "PLANNED"),
    ]

    @pytest.mark.parametrize("from_state, to_state", VALID_CASES)
    def test_valid_transition_succeeds(self, from_state, to_state):
        result = MigrationStateMachine.transition(from_state, to_state)
        assert isinstance(result, MigrationState)
        assert result.value == to_state

    @pytest.mark.parametrize("from_state, to_state", VALID_CASES)
    def test_can_transition_returns_true_for_valid(self, from_state, to_state):
        assert MigrationStateMachine.can_transition(from_state, to_state) is True

    def test_transition_returns_migration_state_enum(self):
        result = MigrationStateMachine.transition("DISCOVERED", "PLANNED")
        assert isinstance(result, MigrationState)

    def test_transition_result_has_correct_value(self):
        result = MigrationStateMachine.transition("PLANNED", "VALIDATING")
        assert result == MigrationState.VALIDATING
        assert result.value == "VALIDATING"


# ---------------------------------------------------------------------------
# 3. Invalid transitions — must be rejected
# ---------------------------------------------------------------------------


class TestInvalidTransitions:
    """Known-invalid transitions must raise InvalidStateTransitionError."""

    INVALID_CASES = [
        # Can't jump over states forward
        ("DISCOVERED", "MIGRATING"),
        ("DISCOVERED", "COMPLETED"),
        ("PLANNED", "MONITORING"),
        ("PLANNED", "MIGRATING"),
        # Can't go backwards arbitrarily from terminal/active states
        ("COMPLETED", "MIGRATING"),
        # COMPLETED -> VALIDATING is VALID (re-plan path), so not listed here
        ("MONITORING", "VALIDATING"),
        ("MONITORING", "PLANNED"),
        # Can't skip the rollback chain
        ("MIGRATING", "ROLLED_BACK"),
        ("ROLLBACK_PENDING", "ROLLED_BACK"),    # must go through ROLLING_BACK
        # Nonsense transitions
        ("COMPLETED", "ROLLING_BACK"),
        ("ROLLED_BACK", "MONITORING"),
        ("FAILED", "COMPLETED"),
    ]

    @pytest.mark.parametrize("from_state, to_state", INVALID_CASES)
    def test_invalid_transition_raises_error(self, from_state, to_state):
        with pytest.raises(InvalidStateTransitionError):
            MigrationStateMachine.transition(from_state, to_state)

    @pytest.mark.parametrize("from_state, to_state", INVALID_CASES)
    def test_can_transition_returns_false_for_invalid(self, from_state, to_state):
        assert MigrationStateMachine.can_transition(from_state, to_state) is False

    def test_invalid_transition_error_is_value_error_subclass(self):
        with pytest.raises(ValueError):
            MigrationStateMachine.transition("DISCOVERED", "COMPLETED")

    def test_invalid_transition_error_message_contains_states(self):
        try:
            MigrationStateMachine.transition("DISCOVERED", "COMPLETED")
        except InvalidStateTransitionError as exc:
            msg = str(exc)
            assert "DISCOVERED" in msg
            assert "COMPLETED" in msg

    def test_invalid_transition_error_contains_allowed_states(self):
        """Error message should hint at the valid choices."""
        try:
            MigrationStateMachine.transition("PLANNED", "MONITORING")
        except InvalidStateTransitionError as exc:
            msg = str(exc)
            # Allowed from PLANNED: VALIDATING, BLOCKED, DISCOVERED
            assert any(s in msg for s in ["VALIDATING", "BLOCKED", "DISCOVERED"]), (
                f"Expected allowed states in error message, got: {msg}"
            )

    def test_unrecognized_state_string_raises_error(self):
        with pytest.raises(InvalidStateTransitionError):
            MigrationStateMachine.transition("NONEXISTENT_STATE", "PLANNED")

    def test_unrecognized_target_state_raises_error(self):
        with pytest.raises(InvalidStateTransitionError):
            MigrationStateMachine.transition("DISCOVERED", "TOTALLY_FAKE_STATE")


# ---------------------------------------------------------------------------
# 4. InvalidStateTransitionError attributes
# ---------------------------------------------------------------------------


class TestInvalidStateTransitionError:
    def test_error_carries_current_state_attribute(self):
        try:
            MigrationStateMachine.transition("DISCOVERED", "COMPLETED")
        except InvalidStateTransitionError as exc:
            assert exc.current_state == "DISCOVERED"

    def test_error_carries_attempted_state_attribute(self):
        try:
            MigrationStateMachine.transition("DISCOVERED", "COMPLETED")
        except InvalidStateTransitionError as exc:
            assert exc.attempted_state == "COMPLETED"

    def test_error_with_reason_included_in_message(self):
        try:
            MigrationStateMachine.transition("DISCOVERED", "COMPLETED", reason="test reason")
        except InvalidStateTransitionError as exc:
            msg = str(exc)
            assert "Allowed" in msg or "PLANNED" in msg


# ---------------------------------------------------------------------------
# 5. Full rollback chain
# ---------------------------------------------------------------------------


class TestRollbackChain:
    def test_full_rollback_chain_succeeds(self):
        """MIGRATING -> ROLLBACK_PENDING -> ROLLING_BACK -> ROLLED_BACK must all succeed."""
        s1 = MigrationStateMachine.transition("MIGRATING", "ROLLBACK_PENDING")
        assert s1 == MigrationState.ROLLBACK_PENDING

        s2 = MigrationStateMachine.transition(s1.value, "ROLLING_BACK")
        assert s2 == MigrationState.ROLLING_BACK

        s3 = MigrationStateMachine.transition(s2.value, "ROLLED_BACK")
        assert s3 == MigrationState.ROLLED_BACK

    def test_rolled_back_can_return_to_discovered(self):
        result = MigrationStateMachine.transition("ROLLED_BACK", "DISCOVERED")
        assert result == MigrationState.DISCOVERED

    def test_rolled_back_can_return_to_planned(self):
        result = MigrationStateMachine.transition("ROLLED_BACK", "PLANNED")
        assert result == MigrationState.PLANNED

    def test_monitoring_rollback_chain(self):
        """Rollback can also be triggered from MONITORING state."""
        s1 = MigrationStateMachine.transition("MONITORING", "ROLLBACK_PENDING")
        assert s1 == MigrationState.ROLLBACK_PENDING


# ---------------------------------------------------------------------------
# 6. Full happy-path lifecycle
# ---------------------------------------------------------------------------


class TestHappyPathLifecycle:
    def test_full_lifecycle_discovered_to_completed(self):
        """
        Simulate the canonical happy-path lifecycle:
        DISCOVERED -> PLANNED -> VALIDATING -> MIGRATING -> MONITORING -> COMPLETED
        """
        transitions = [
            ("DISCOVERED", "PLANNED"),
            ("PLANNED", "VALIDATING"),
            ("VALIDATING", "MIGRATING"),
            ("MIGRATING", "MONITORING"),
            ("MONITORING", "COMPLETED"),
        ]
        current = "DISCOVERED"
        for from_s, to_s in transitions:
            result = MigrationStateMachine.transition(from_s, to_s)
            assert result.value == to_s, f"Expected {to_s}, got {result.value}"
            current = to_s

        assert current == "COMPLETED"

    def test_re_plan_after_completed(self):
        """COMPLETED service can be re-planned for the next upgrade phase."""
        result = MigrationStateMachine.transition("COMPLETED", "PLANNED")
        assert result == MigrationState.PLANNED

    def test_blocked_recovery_path(self):
        """BLOCKED -> PLANNED -> VALIDATING -> MIGRATING (full recovery)."""
        s1 = MigrationStateMachine.transition("BLOCKED", "PLANNED")
        assert s1 == MigrationState.PLANNED

        s2 = MigrationStateMachine.transition(s1.value, "VALIDATING")
        assert s2 == MigrationState.VALIDATING

        s3 = MigrationStateMachine.transition(s2.value, "MIGRATING")
        assert s3 == MigrationState.MIGRATING


# ---------------------------------------------------------------------------
# 7. can_transition method
# ---------------------------------------------------------------------------


class TestCanTransitionMethod:
    def test_returns_bool(self):
        result = MigrationStateMachine.can_transition("DISCOVERED", "PLANNED")
        assert isinstance(result, bool)

    def test_returns_false_for_garbage_states(self):
        assert MigrationStateMachine.can_transition("GARBAGE", "PLANNED") is False
        assert MigrationStateMachine.can_transition("DISCOVERED", "RUBBISH") is False

    def test_case_sensitive_state_parsing(self):
        """State machine uses MigrationState(state.upper()) so lowercase should work."""
        assert MigrationStateMachine.can_transition("discovered", "planned") is True


# ---------------------------------------------------------------------------
# 8. StateTransitionRecord schema
# ---------------------------------------------------------------------------


class TestStateTransitionRecord:
    def test_record_creation_defaults(self):
        record = StateTransitionRecord(
            service_id="svc-123",
            from_state="DISCOVERED",
            to_state="PLANNED",
        )
        assert record.service_id == "svc-123"
        assert record.from_state == "DISCOVERED"
        assert record.to_state == "PLANNED"
        assert record.success is True
        assert record.reason is None
        assert isinstance(record.timestamp, datetime.datetime)

    def test_record_with_reason(self):
        record = StateTransitionRecord(
            service_id="svc-abc",
            from_state="MIGRATING",
            to_state="ROLLBACK_PENDING",
            reason="Health check failed after 3 retries",
        )
        assert record.reason == "Health check failed after 3 retries"
        assert record.success is True

    def test_record_failed_transition(self):
        record = StateTransitionRecord(
            service_id="svc-xyz",
            from_state="PLANNED",
            to_state="VALIDATING",
            success=False,
            reason="Compatibility check returned blockers",
        )
        assert record.success is False

    def test_record_serializes_to_dict(self):
        record = StateTransitionRecord(
            service_id="svc-1",
            from_state="DISCOVERED",
            to_state="PLANNED",
        )
        data = record.model_dump()
        assert "service_id" in data
        assert "from_state" in data
        assert "to_state" in data
        assert "timestamp" in data
        assert "success" in data


# ---------------------------------------------------------------------------
# 9. Module singleton
# ---------------------------------------------------------------------------


class TestModuleSingleton:
    def test_singleton_valid_transition(self):
        """Module-level state_machine object must work identically to class methods."""
        result = state_machine.transition("DISCOVERED", "PLANNED")
        assert result == MigrationState.PLANNED

    def test_singleton_invalid_transition_raises(self):
        with pytest.raises(InvalidStateTransitionError):
            state_machine.transition("DISCOVERED", "COMPLETED")

    def test_singleton_can_transition(self):
        assert state_machine.can_transition("MONITORING", "COMPLETED") is True
        assert state_machine.can_transition("MONITORING", "DISCOVERED") is False


# ---------------------------------------------------------------------------
# 10. Persistence integration test (using in-memory SQLite via conftest fixtures)
# ---------------------------------------------------------------------------


class TestStatePersistenceModel:
    def test_state_transition_history_orm_model_importable(self):
        """StateTransitionHistory must be importable from models."""
        from crypto_agility.models import StateTransitionHistory
        assert StateTransitionHistory.__tablename__ == "state_transition_history"

    def test_state_transition_history_columns_exist(self):
        from crypto_agility.models import StateTransitionHistory
        columns = {col.name for col in StateTransitionHistory.__table__.columns}
        required_columns = {"id", "service_id", "from_state", "to_state", "reason", "timestamp"}
        missing = required_columns - columns
        assert missing == set(), f"Missing columns in StateTransitionHistory: {missing}"

    def test_service_migration_state_persisted_via_db(self, test_db_session):
        """
        Simulate updating service.migration_state and writing StateTransitionHistory:
        the persisted values must match the state machine output.
        """
        import uuid
        from crypto_agility.models import Environment, Service, StateTransitionHistory

        # Create minimal environment + service
        env = Environment(id=str(uuid.uuid4()), name="test-env-sm")
        test_db_session.add(env)
        test_db_session.flush()

        svc = Service(
            id=str(uuid.uuid4()),
            environment_id=env.id,
            name="test-svc",
            namespace="default",
            migration_state="DISCOVERED",
            crypto_profile="LEGACY",
        )
        test_db_session.add(svc)
        test_db_session.flush()

        # Perform a valid transition via the state machine
        from_state = svc.migration_state
        new_state = state_machine.transition(from_state, "PLANNED")

        # Update and persist
        svc.migration_state = new_state.value
        history = StateTransitionHistory(
            service_id=svc.id,
            from_state=from_state,
            to_state=new_state.value,
            reason="M6 unit test persistence check",
        )
        test_db_session.add(history)
        test_db_session.commit()

        # Verify persisted state
        reloaded_svc = test_db_session.get(Service, svc.id)
        assert reloaded_svc.migration_state == "PLANNED"

        # Verify history record
        history_records = (
            test_db_session.query(StateTransitionHistory)
            .filter(StateTransitionHistory.service_id == svc.id)
            .all()
        )
        assert len(history_records) == 1
        assert history_records[0].from_state == "DISCOVERED"
        assert history_records[0].to_state == "PLANNED"
        assert history_records[0].reason == "M6 unit test persistence check"

    def test_invalid_transition_leaves_state_unchanged(self, test_db_session):
        """
        If the state machine raises, the service state must NOT be mutated.
        """
        import uuid
        from crypto_agility.models import Environment, Service

        env = Environment(id=str(uuid.uuid4()), name="test-env-sm2")
        test_db_session.add(env)
        test_db_session.flush()

        svc = Service(
            id=str(uuid.uuid4()),
            environment_id=env.id,
            name="immutable-svc",
            namespace="default",
            migration_state="DISCOVERED",
        )
        test_db_session.add(svc)
        test_db_session.flush()

        # Attempt invalid transition
        with pytest.raises(InvalidStateTransitionError):
            state_machine.transition(svc.migration_state, "COMPLETED")

        # State must remain unchanged
        test_db_session.refresh(svc)
        assert svc.migration_state == "DISCOVERED"
