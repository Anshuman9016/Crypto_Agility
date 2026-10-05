"""
M6 Unit Tests — Cryptographic Compatibility Engine
===================================================

Tests cover:
  1. Compatible pair scenarios (all 7 compatible combinations)
  2. Incompatible pair scenarios (LEGACY→MIGRATED, MIGRATED→LEGACY)
  3. Unknown capability pairs (defensive path)
  4. Proposed migration safety — safe migrations
  5. Proposed migration safety — blocked by upstream LEGACY caller
  6. Proposed migration safety — blocked by downstream LEGACY dependency
  7. Proposed migration safety — LEGACY→MIGRATED leap warning
  8. HYBRID_CAPABLE fallback warning
  9. Recommended actions on incompatible paths
"""

import pytest
from crypto_agility.compatibility import (
    CompatibilityEngine,
    CompatibilityEvaluation,
    MigrationSafetyCheck,
    CryptoCapability,
    compatibility_engine,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def engine() -> CompatibilityEngine:
    """Fresh engine instance per test."""
    return CompatibilityEngine()


# ---------------------------------------------------------------------------
# 1. Compatible pair scenarios
# ---------------------------------------------------------------------------


class TestCompatiblePairs:
    """All combinations that MUST succeed without blockers."""

    COMPATIBLE_PAIRS = [
        ("LEGACY", "LEGACY"),
        ("LEGACY", "HYBRID_CAPABLE"),
        ("HYBRID_CAPABLE", "LEGACY"),
        ("HYBRID_CAPABLE", "HYBRID_CAPABLE"),
        ("HYBRID_CAPABLE", "MIGRATED"),
        ("MIGRATED", "HYBRID_CAPABLE"),
        ("MIGRATED", "MIGRATED"),
    ]

    @pytest.mark.parametrize("src_cap, tgt_cap", COMPATIBLE_PAIRS)
    def test_compatible_pair_returns_true(self, engine, src_cap, tgt_cap):
        result = engine.evaluate_pair(
            source_name="svc-a",
            source_capability=src_cap,
            target_name="svc-b",
            target_capability=tgt_cap,
        )
        assert isinstance(result, CompatibilityEvaluation)
        assert result.compatible is True, (
            f"Expected {src_cap}→{tgt_cap} to be COMPATIBLE, got blockers: {result.blockers}"
        )
        assert result.blockers == [], (
            f"Expected no blockers for {src_cap}→{tgt_cap}, got: {result.blockers}"
        )

    @pytest.mark.parametrize("src_cap, tgt_cap", COMPATIBLE_PAIRS)
    def test_compatible_pair_service_names_preserved(self, engine, src_cap, tgt_cap):
        result = engine.evaluate_pair(
            source_name="upstream-svc",
            source_capability=src_cap,
            target_name="downstream-svc",
            target_capability=tgt_cap,
        )
        assert result.source_service == "upstream-svc"
        assert result.target_service == "downstream-svc"
        assert result.source_capability == src_cap
        assert result.target_capability == tgt_cap

    def test_legacy_to_legacy_no_warnings(self, engine):
        """Pure LEGACY<->LEGACY communication should generate no warnings."""
        result = engine.evaluate_pair("svc-a", "LEGACY", "svc-b", "LEGACY")
        assert result.compatible is True
        assert result.warnings == []

    def test_migrated_to_migrated_no_blockers_no_warnings(self, engine):
        """Two fully migrated services communicate cleanly."""
        result = engine.evaluate_pair("svc-a", "MIGRATED", "svc-b", "MIGRATED")
        assert result.compatible is True
        assert result.blockers == []
        assert result.warnings == []

    def test_hybrid_to_legacy_produces_fallback_warning(self, engine):
        """HYBRID_CAPABLE connecting to LEGACY falls back to TLS 1.2 — must warn."""
        result = engine.evaluate_pair(
            source_name="hybrid-svc",
            source_capability="HYBRID_CAPABLE",
            target_name="legacy-svc",
            target_capability="LEGACY",
        )
        assert result.compatible is True
        assert len(result.warnings) >= 1
        assert any("fallback" in w.lower() or "legacy" in w.lower() for w in result.warnings), (
            f"Expected a TLS fallback warning, got: {result.warnings}"
        )

    def test_hybrid_to_migrated_fully_compatible(self, engine):
        """HYBRID->MIGRATED is the preferred upgrade path — no warnings expected."""
        result = engine.evaluate_pair("hybrid-svc", "HYBRID_CAPABLE", "migrated-svc", "MIGRATED")
        assert result.compatible is True
        assert result.blockers == []


# ---------------------------------------------------------------------------
# 2. Incompatible pair scenarios
# ---------------------------------------------------------------------------


class TestIncompatiblePairs:
    """Combinations that MUST fail with human-readable blockers."""

    INCOMPATIBLE_PAIRS = [
        ("LEGACY", "MIGRATED"),
        ("MIGRATED", "LEGACY"),
    ]

    @pytest.mark.parametrize("src_cap, tgt_cap", INCOMPATIBLE_PAIRS)
    def test_incompatible_pair_returns_false(self, engine, src_cap, tgt_cap):
        result = engine.evaluate_pair(
            source_name="svc-a",
            source_capability=src_cap,
            target_name="svc-b",
            target_capability=tgt_cap,
        )
        assert result.compatible is False, (
            f"Expected {src_cap}->>{tgt_cap} to be INCOMPATIBLE"
        )

    @pytest.mark.parametrize("src_cap, tgt_cap", INCOMPATIBLE_PAIRS)
    def test_incompatible_pair_has_human_readable_blockers(self, engine, src_cap, tgt_cap):
        result = engine.evaluate_pair("svc-a", src_cap, "svc-b", tgt_cap)
        assert len(result.blockers) >= 1, "Must have at least one blocker message"
        for blocker in result.blockers:
            assert isinstance(blocker, str) and len(blocker) > 20, (
                f"Blocker message must be human-readable, got: '{blocker}'"
            )

    def test_legacy_client_to_migrated_server_specific_reason(self, engine):
        """LEGACY client trying to reach a MIGRATED server — TLS handshake will fail."""
        result = engine.evaluate_pair(
            source_name="old-client",
            source_capability="LEGACY",
            target_name="new-server",
            target_capability="MIGRATED",
        )
        assert result.compatible is False
        combined_blockers = " ".join(result.blockers).lower()
        assert any(
            kw in combined_blockers
            for kw in ["tls 1.2", "tls1.2", "legacy", "handshake", "protocol", "cipher"]
        ), f"Expected TLS protocol reason in blockers, got: {result.blockers}"

    def test_migrated_client_to_legacy_server_specific_reason(self, engine):
        """MIGRATED client cannot connect to LEGACY server — server too old."""
        result = engine.evaluate_pair(
            source_name="new-client",
            source_capability="MIGRATED",
            target_name="old-server",
            target_capability="LEGACY",
        )
        assert result.compatible is False
        combined_blockers = " ".join(result.blockers).lower()
        assert any(
            kw in combined_blockers
            for kw in ["tls 1.2", "tls1.2", "legacy", "cipher", "protocol", "only supports"]
        ), f"Expected TLS protocol reason in blockers, got: {result.blockers}"

    def test_legacy_to_migrated_has_recommended_action(self, engine):
        """Incompatible result must provide a remediation recommendation."""
        result = engine.evaluate_pair("legacy-client", "LEGACY", "migrated-server", "MIGRATED")
        assert result.recommended_action is not None
        assert len(result.recommended_action) > 10
        assert "HYBRID" in result.recommended_action.upper(), (
            f"Recommendation should suggest HYBRID_CAPABLE intermediate step, got: {result.recommended_action}"
        )

    def test_migrated_to_legacy_has_recommended_action(self, engine):
        result = engine.evaluate_pair("migrated-client", "MIGRATED", "legacy-server", "LEGACY")
        assert result.recommended_action is not None
        assert len(result.recommended_action) > 10


# ---------------------------------------------------------------------------
# 3. Unknown / invalid capability pairs
# ---------------------------------------------------------------------------


class TestUnknownCapabilityPairs:
    def test_unknown_source_capability_returns_incompatible(self, engine):
        result = engine.evaluate_pair("svc-a", "QUANTUM_SAFE_V99", "svc-b", "LEGACY")
        assert result.compatible is False
        assert len(result.blockers) >= 1
        assert any("unknown" in b.lower() for b in result.blockers)

    def test_unknown_target_capability_returns_incompatible(self, engine):
        result = engine.evaluate_pair("svc-a", "LEGACY", "svc-b", "SUPER_SECURE_V2")
        assert result.compatible is False

    def test_case_insensitive_capability_resolution(self, engine):
        """Capability strings should be normalised (upper-cased) before lookup."""
        result_lower = engine.evaluate_pair("a", "legacy", "b", "legacy")
        result_upper = engine.evaluate_pair("a", "LEGACY", "b", "LEGACY")
        assert result_lower.compatible == result_upper.compatible

    def test_whitespace_stripped_from_capabilities(self, engine):
        result = engine.evaluate_pair("a", "  LEGACY  ", "b", " MIGRATED ")
        # Should resolve to LEGACY->MIGRATED (incompatible)
        assert result.compatible is False


# ---------------------------------------------------------------------------
# 4. Migration safety validation — safe path
# ---------------------------------------------------------------------------


class TestMigrationSafetyValidation:
    def test_safe_migration_no_upstreams_no_downstreams(self, engine):
        """Isolated service with no callers/dependencies can always be migrated."""
        result = engine.validate_proposed_migration(
            service_name="isolated-svc",
            current_capability="LEGACY",
            proposed_capability="HYBRID_CAPABLE",
            upstream_callers=[],
            downstream_targets=[],
        )
        assert isinstance(result, MigrationSafetyCheck)
        assert result.is_safe is True
        assert result.blockers == []

    def test_safe_migration_with_hybrid_capable_upstream(self, engine):
        """HYBRID_CAPABLE upstream -> MIGRATED server is allowed."""
        result = engine.validate_proposed_migration(
            service_name="target-svc",
            current_capability="LEGACY",
            proposed_capability="MIGRATED",
            upstream_callers=[
                {"name": "upstream-hybrid", "crypto_profile": "HYBRID_CAPABLE"},
            ],
            downstream_targets=[],
        )
        assert result.is_safe is True
        assert result.blockers == []

    def test_safe_migration_all_hybrid_ecosystem(self, engine):
        """All services HYBRID_CAPABLE — any target migration state is safe."""
        result = engine.validate_proposed_migration(
            service_name="svc-b",
            current_capability="HYBRID_CAPABLE",
            proposed_capability="MIGRATED",
            upstream_callers=[
                {"name": "svc-a", "crypto_profile": "HYBRID_CAPABLE"},
            ],
            downstream_targets=[
                {"name": "svc-c", "crypto_profile": "HYBRID_CAPABLE"},
            ],
        )
        assert result.is_safe is True

    def test_safe_migration_includes_per_pair_evaluations(self, engine):
        """validate_proposed_migration must return a list of per-pair evaluations."""
        result = engine.validate_proposed_migration(
            service_name="svc-b",
            current_capability="LEGACY",
            proposed_capability="HYBRID_CAPABLE",
            upstream_callers=[{"name": "svc-a", "crypto_profile": "LEGACY"}],
            downstream_targets=[{"name": "svc-c", "crypto_profile": "LEGACY"}],
        )
        assert result.evaluations is not None
        assert len(result.evaluations) == 2  # 1 upstream + 1 downstream


# ---------------------------------------------------------------------------
# 5. Migration safety — blocked by upstream LEGACY caller
# ---------------------------------------------------------------------------


class TestMigrationBlockedByUpstream:
    def test_legacy_upstream_blocks_migrated_target(self, engine):
        """
        If a LEGACY upstream caller tries to reach a MIGRATED server, the migration
        is blocked by the compatibility engine.
        Rule: LEGACY client cannot connect to MIGRATED server.
        """
        result = engine.validate_proposed_migration(
            service_name="payment-api",
            current_capability="LEGACY",
            proposed_capability="MIGRATED",
            upstream_callers=[
                {"name": "legacy-frontend", "crypto_profile": "LEGACY"},
            ],
            downstream_targets=[],
        )
        assert result.is_safe is False
        assert len(result.blockers) >= 1
        combined = " ".join(result.blockers).lower()
        assert any(kw in combined for kw in ["upstream", "caller", "conflict"]), (
            f"Expected upstream conflict in blockers: {result.blockers}"
        )

    def test_multiple_legacy_upstreams_generate_multiple_blockers(self, engine):
        result = engine.validate_proposed_migration(
            service_name="api-gateway",
            current_capability="LEGACY",
            proposed_capability="MIGRATED",
            upstream_callers=[
                {"name": "frontend-a", "crypto_profile": "LEGACY"},
                {"name": "frontend-b", "crypto_profile": "LEGACY"},
            ],
            downstream_targets=[],
        )
        assert result.is_safe is False
        assert len(result.blockers) >= 2

    def test_mixed_upstreams_one_legacy_still_blocked(self, engine):
        """Even one LEGACY upstream among many HYBRID_CAPABLE ones is a hard blocker."""
        result = engine.validate_proposed_migration(
            service_name="auth-svc",
            current_capability="LEGACY",
            proposed_capability="MIGRATED",
            upstream_callers=[
                {"name": "svc-hybrid-1", "crypto_profile": "HYBRID_CAPABLE"},
                {"name": "svc-legacy-bad", "crypto_profile": "LEGACY"},
                {"name": "svc-hybrid-2", "crypto_profile": "HYBRID_CAPABLE"},
            ],
            downstream_targets=[],
        )
        assert result.is_safe is False
        assert len(result.blockers) >= 1


# ---------------------------------------------------------------------------
# 6. Migration safety — blocked by downstream LEGACY dependency
# ---------------------------------------------------------------------------


class TestMigrationBlockedByDownstream:
    def test_migrated_client_blocked_by_legacy_downstream(self, engine):
        """
        If we migrate a service to MIGRATED, it becomes a MIGRATED client.
        That MIGRATED client cannot then call LEGACY downstream servers.
        """
        result = engine.validate_proposed_migration(
            service_name="orchestrator",
            current_capability="LEGACY",
            proposed_capability="MIGRATED",
            upstream_callers=[],
            downstream_targets=[
                {"name": "database-proxy", "crypto_profile": "LEGACY"},
            ],
        )
        assert result.is_safe is False
        combined = " ".join(result.blockers).lower()
        assert any(kw in combined for kw in ["downstream", "dependency", "conflict"]), (
            f"Expected downstream conflict in blockers: {result.blockers}"
        )

    def test_multiple_downstream_legacy_all_blocked(self, engine):
        result = engine.validate_proposed_migration(
            service_name="svc-x",
            current_capability="LEGACY",
            proposed_capability="MIGRATED",
            upstream_callers=[],
            downstream_targets=[
                {"name": "dep-a", "crypto_profile": "LEGACY"},
                {"name": "dep-b", "crypto_profile": "LEGACY"},
            ],
        )
        assert result.is_safe is False
        assert len(result.blockers) >= 2

    def test_downstream_hybrid_is_safe(self, engine):
        """MIGRATED client can safely connect to HYBRID_CAPABLE downstream."""
        result = engine.validate_proposed_migration(
            service_name="orchestrator",
            current_capability="LEGACY",
            proposed_capability="MIGRATED",
            upstream_callers=[],
            downstream_targets=[
                {"name": "hybrid-db", "crypto_profile": "HYBRID_CAPABLE"},
            ],
        )
        assert result.is_safe is True
        assert result.blockers == []


# ---------------------------------------------------------------------------
# 7. Migration safety — direct LEGACY->MIGRATED leap warning
# ---------------------------------------------------------------------------


class TestMigrationLeapWarning:
    def test_legacy_to_migrated_produces_leap_warning(self, engine):
        """Skipping HYBRID_CAPABLE phase should generate an advisory warning."""
        result = engine.validate_proposed_migration(
            service_name="svc-a",
            current_capability="LEGACY",
            proposed_capability="MIGRATED",
            upstream_callers=[],
            downstream_targets=[],
        )
        assert len(result.warnings) >= 1
        combined_warnings = " ".join(result.warnings).lower()
        assert any(
            kw in combined_warnings
            for kw in ["leap", "direct", "intermediate", "hybrid", "phase", "leaping"]
        ), f"Expected LEGACY->MIGRATED leap warning, got: {result.warnings}"

    def test_legacy_to_hybrid_no_leap_warning(self, engine):
        """LEGACY->HYBRID_CAPABLE is the proper step, no leap warning."""
        result = engine.validate_proposed_migration(
            service_name="svc-a",
            current_capability="LEGACY",
            proposed_capability="HYBRID_CAPABLE",
            upstream_callers=[],
            downstream_targets=[],
        )
        leap_warnings = [
            w for w in result.warnings
            if "leap" in w.lower() or "direct" in w.lower() or "intermediate" in w.lower()
        ]
        assert leap_warnings == [], f"Unexpected leap warnings for HYBRID step: {leap_warnings}"


# ---------------------------------------------------------------------------
# 8. Module singleton and result structure
# ---------------------------------------------------------------------------


class TestModuleSingleton:
    def test_module_singleton_compatible(self):
        """The module-level singleton must function identically to a new instance."""
        result = compatibility_engine.evaluate_pair("a", "LEGACY", "b", "LEGACY")
        assert result.compatible is True

    def test_result_is_pydantic_model(self):
        result = compatibility_engine.evaluate_pair("a", "MIGRATED", "b", "LEGACY")
        assert isinstance(result, CompatibilityEvaluation)
        data = result.model_dump()
        assert "compatible" in data
        assert "blockers" in data
        assert "warnings" in data

    def test_safety_check_is_pydantic_model(self):
        result = compatibility_engine.validate_proposed_migration(
            "svc", "LEGACY", "HYBRID_CAPABLE", [], []
        )
        assert isinstance(result, MigrationSafetyCheck)
        data = result.model_dump()
        assert "is_safe" in data
        assert "blockers" in data
        assert "warnings" in data
        assert "evaluations" in data


# ---------------------------------------------------------------------------
# 9. CryptoCapability enum
# ---------------------------------------------------------------------------


class TestCryptoCapabilityEnum:
    def test_enum_values_exist(self):
        assert CryptoCapability.LEGACY == "LEGACY"
        assert CryptoCapability.HYBRID_CAPABLE == "HYBRID_CAPABLE"
        assert CryptoCapability.MIGRATED == "MIGRATED"

    def test_all_matrix_entries_use_valid_enum_keys(self):
        """Every rule key in the matrix must only use valid CryptoCapability values."""
        valid_values = {cap.value for cap in CryptoCapability}
        eng = CompatibilityEngine()
        for src, tgt in eng.COMPATIBILITY_RULES.keys():
            assert src in valid_values, f"Unknown source capability in rule: {src}"
            assert tgt in valid_values, f"Unknown target capability in rule: {tgt}"
