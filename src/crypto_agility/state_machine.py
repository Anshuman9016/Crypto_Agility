"""
Migration State Machine.

Encapsulates explicit lifecycle transitions for cryptographic migration orchestration.

States:
- DISCOVERED: Discovered in testbed / cluster
- PLANNED: Included in a migration plan
- VALIDATING: Undergoing pre-migration compatibility & safety checks
- MIGRATING: Actively applying configuration / TLS upgrade
- MONITORING: Post-migration telemetry observation window
- COMPLETED: Verified healthy; migration successful
- BLOCKED: Pre-migration validation failed (incompatibility blocker)
- FAILED: Migration failed or telemetry showed regressions
- ROLLBACK_PENDING: Failure detected; awaiting rollback initiation
- ROLLING_BACK: Restoring snapshot/previous capability profile
- ROLLED_BACK: Successfully restored and verified previous state
"""

from enum import Enum
from typing import Dict, Set, Optional
from datetime import datetime, timezone
from pydantic import BaseModel, Field


class MigrationState(str, Enum):
    DISCOVERED = "DISCOVERED"
    PLANNED = "PLANNED"
    VALIDATING = "VALIDATING"
    MIGRATING = "MIGRATING"
    MONITORING = "MONITORING"
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    ROLLBACK_PENDING = "ROLLBACK_PENDING"
    ROLLING_BACK = "ROLLING_BACK"
    ROLLED_BACK = "ROLLED_BACK"


class InvalidStateTransitionError(ValueError):
    """Raised when an illegal migration state transition is attempted."""

    def __init__(self, current_state: str, attempted_state: str, reason: Optional[str] = None):
        msg = f"Invalid state transition: Cannot move from '{current_state}' to '{attempted_state}'."
        if reason:
            msg += f" Reason: {reason}"
        super().__init__(msg)
        self.current_state = current_state
        self.attempted_state = attempted_state


class StateTransitionRecord(BaseModel):
    service_id: str
    from_state: str
    to_state: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    reason: Optional[str] = None
    success: bool = True


class MigrationStateMachine:
    """
    Deterministic State Machine governing valid transitions in service migration lifecycle.
    """

    # Explicit transition dictionary: Current State -> Set of Allowed Next States
    VALID_TRANSITIONS: Dict[MigrationState, Set[MigrationState]] = {
        MigrationState.DISCOVERED: {
            MigrationState.PLANNED,
            MigrationState.VALIDATING,
        },
        MigrationState.PLANNED: {
            MigrationState.VALIDATING,
            MigrationState.BLOCKED,
            MigrationState.DISCOVERED,
        },
        MigrationState.VALIDATING: {
            MigrationState.MIGRATING,
            MigrationState.BLOCKED,
            MigrationState.FAILED,
            MigrationState.PLANNED,
        },
        MigrationState.MIGRATING: {
            MigrationState.MONITORING,
            MigrationState.FAILED,
            MigrationState.ROLLBACK_PENDING,
        },
        MigrationState.MONITORING: {
            MigrationState.COMPLETED,
            MigrationState.FAILED,
            MigrationState.ROLLBACK_PENDING,
        },
        MigrationState.COMPLETED: {
            # Completed service can be re-planned for next phase (e.g. HYBRID -> MIGRATED)
            MigrationState.PLANNED,
            MigrationState.VALIDATING,
            MigrationState.DISCOVERED,
        },
        MigrationState.BLOCKED: {
            # Blocked service can be re-validated after upstream/downstream changes
            MigrationState.VALIDATING,
            MigrationState.PLANNED,
            MigrationState.DISCOVERED,
        },
        MigrationState.FAILED: {
            MigrationState.ROLLBACK_PENDING,
            MigrationState.ROLLING_BACK,
            MigrationState.DISCOVERED,
        },
        MigrationState.ROLLBACK_PENDING: {
            MigrationState.ROLLING_BACK,
            MigrationState.FAILED,
        },
        MigrationState.ROLLING_BACK: {
            MigrationState.ROLLED_BACK,
            MigrationState.FAILED,
        },
        MigrationState.ROLLED_BACK: {
            # Rolled back service returns to discovered/planned pool for re-planning
            MigrationState.DISCOVERED,
            MigrationState.PLANNED,
            MigrationState.VALIDATING,
        },
    }

    @classmethod
    def can_transition(cls, current_state: str, target_state: str) -> bool:
        """Checks whether a transition from current_state to target_state is allowed."""
        try:
            curr_enum = MigrationState(current_state.upper())
            target_enum = MigrationState(target_state.upper())
            return target_enum in cls.VALID_TRANSITIONS.get(curr_enum, set())
        except (ValueError, KeyError):
            return False

    @classmethod
    def transition(
        cls, current_state: str, target_state: str, reason: Optional[str] = None
    ) -> MigrationState:
        """
        Executes and validates a state transition.
        Raises InvalidStateTransitionError if the transition is illegal.
        """
        try:
            curr_enum = MigrationState(current_state.upper())
            target_enum = MigrationState(target_state.upper())
        except ValueError as err:
            raise InvalidStateTransitionError(
                current_state, target_state, reason=f"Unrecognized state: {err}"
            )

        allowed_targets = cls.VALID_TRANSITIONS.get(curr_enum, set())
        if target_enum not in allowed_targets:
            raise InvalidStateTransitionError(
                curr_enum.value,
                target_enum.value,
                reason=f"Allowed transitions from '{curr_enum.value}' are {[s.value for s in allowed_targets]}",
            )

        return target_enum


state_machine = MigrationStateMachine()
