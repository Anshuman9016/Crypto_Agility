"""
Cryptographic Compatibility Engine.

This module evaluates cryptographic interoperability between communicating microservices
under proposed migration states.

Rules:
1. Strict TLS 1.3 / MIGRATED servers reject LEGACY clients (TLS 1.2 only).
2. Strict TLS 1.3 / MIGRATED clients cannot connect to LEGACY servers (TLS 1.2 only).
3. HYBRID_CAPABLE endpoints can interoperate with both LEGACY and MIGRATED endpoints.
4. Upgrading a service directly from LEGACY to MIGRATED while any upstream client is LEGACY
   violates dependency safety and causes a hard blocker.
5. All rule violations produce clear, human-readable blocker descriptions.
"""

from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from enum import Enum


class CryptoCapability(str, Enum):
    LEGACY = "LEGACY"
    HYBRID_CAPABLE = "HYBRID_CAPABLE"
    MIGRATED = "MIGRATED"


class CompatibilityEvaluation(BaseModel):
    """Structured evaluation result for a pair of services or proposed migration step."""

    source_service: str
    target_service: str
    source_capability: str
    target_capability: str
    compatible: bool
    blockers: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    recommended_action: Optional[str] = None


class MigrationSafetyCheck(BaseModel):
    """Evaluation result for migrating a specific service to a new target capability."""

    target_service: str
    current_capability: str
    proposed_capability: str
    is_safe: bool
    blockers: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    evaluations: List[CompatibilityEvaluation] = Field(default_factory=list)


class CompatibilityEngine:
    """Deterministic Rule-Based Compatibility Engine."""

    # Explicit pair compatibility matrix: (client_profile, server_profile) -> (is_compatible, blocker_reason)
    COMPATIBILITY_RULES: Dict[tuple, tuple] = {
        ("LEGACY", "LEGACY"): (True, None),
        ("LEGACY", "HYBRID_CAPABLE"): (True, None),
        (
            "LEGACY",
            "MIGRATED",
        ): (
            False,
            "Client enforces TLS 1.2 max with legacy ciphers, but Server requires strict TLS 1.3 (PQC Ready). Handshake will fail (SSL: UNSUPPORTED_PROTOCOL).",
        ),
        ("HYBRID_CAPABLE", "LEGACY"): (True, None),
        ("HYBRID_CAPABLE", "HYBRID_CAPABLE"): (True, None),
        ("HYBRID_CAPABLE", "MIGRATED"): (True, None),
        (
            "MIGRATED",
            "LEGACY",
        ): (
            False,
            "Client enforces strict TLS 1.3 with modern PQC ciphers, but Server only supports TLS 1.2 legacy cipher suites.",
        ),
        ("MIGRATED", "HYBRID_CAPABLE"): (True, None),
        ("MIGRATED", "MIGRATED"): (True, None),
    }

    def evaluate_pair(
        self,
        source_name: str,
        source_capability: str,
        target_name: str,
        target_capability: str,
    ) -> CompatibilityEvaluation:
        """Evaluates point-to-point compatibility between client (source) and server (target)."""
        src = source_capability.upper().strip()
        tgt = target_capability.upper().strip()

        rule = self.COMPATIBILITY_RULES.get((src, tgt))
        if rule is None:
            return CompatibilityEvaluation(
                source_service=source_name,
                target_service=target_name,
                source_capability=src,
                target_capability=tgt,
                compatible=False,
                blockers=[f"Unknown capability pair: ({src}, {tgt})"],
            )

        is_compatible, blocker_reason = rule
        blockers = [blocker_reason] if blocker_reason else []
        warnings = []

        if src == "HYBRID_CAPABLE" and tgt == "LEGACY":
            warnings.append(
                f"Connection between '{source_name}' and '{target_name}' falls back to classic TLS 1.2 legacy cryptography."
            )

        recommended_action = None
        if not is_compatible:
            if src == "LEGACY" and tgt == "MIGRATED":
                recommended_action = (
                    f"Upgrade upstream client '{source_name}' to HYBRID_CAPABLE before migrating '{target_name}' to MIGRATED."
                )
            elif src == "MIGRATED" and tgt == "LEGACY":
                recommended_action = (
                    f"Upgrade downstream server '{target_name}' to HYBRID_CAPABLE or MIGRATED before migrating '{source_name}'."
                )

        return CompatibilityEvaluation(
            source_service=source_name,
            target_service=target_name,
            source_capability=src,
            target_capability=tgt,
            compatible=is_compatible,
            blockers=blockers,
            warnings=warnings,
            recommended_action=recommended_action,
        )

    def validate_proposed_migration(
        self,
        service_name: str,
        current_capability: str,
        proposed_capability: str,
        upstream_callers: List[Dict[str, str]],  # List of {"name": ..., "crypto_profile": ...}
        downstream_targets: List[Dict[str, str]], # List of {"name": ..., "crypto_profile": ...}
    ) -> MigrationSafetyCheck:
        """
        Validates whether transitioning `service_name` to `proposed_capability` is safe
        across all its upstream callers and downstream dependencies.
        """
        blockers: List[str] = []
        warnings: List[str] = []
        evaluations: List[CompatibilityEvaluation] = []

        # 1. Evaluate impact on upstream callers (where service_name is the Server)
        for caller in upstream_callers:
            c_name = caller.get("name", "upstream-service")
            c_profile = caller.get("crypto_profile", "LEGACY")

            eval_res = self.evaluate_pair(
                source_name=c_name,
                source_capability=c_profile,
                target_name=service_name,
                target_capability=proposed_capability,
            )
            evaluations.append(eval_res)
            if not eval_res.compatible:
                blockers.extend(
                    [f"Upstream Caller Conflict: {b}" for b in eval_res.blockers]
                )
            warnings.extend(eval_res.warnings)

        # 2. Evaluate impact on downstream dependencies (where service_name is the Client)
        for dep in downstream_targets:
            d_name = dep.get("name", "downstream-service")
            d_profile = dep.get("crypto_profile", "LEGACY")

            eval_res = self.evaluate_pair(
                source_name=service_name,
                source_capability=proposed_capability,
                target_name=d_name,
                target_capability=d_profile,
            )
            evaluations.append(eval_res)
            if not eval_res.compatible:
                blockers.extend(
                    [f"Downstream Dependency Conflict: {b}" for b in eval_res.blockers]
                )
            warnings.extend(eval_res.warnings)

        # 3. Direct transition jump warning
        if (
            current_capability.upper() == "LEGACY"
            and proposed_capability.upper() == "MIGRATED"
        ):
            warnings.append(
                f"Service '{service_name}' is leaping directly from LEGACY to MIGRATED without intermediate HYBRID_CAPABLE state."
            )

        return MigrationSafetyCheck(
            target_service=service_name,
            current_capability=current_capability,
            proposed_capability=proposed_capability,
            is_safe=len(blockers) == 0,
            blockers=blockers,
            warnings=warnings,
            evaluations=evaluations,
        )


compatibility_engine = CompatibilityEngine()
