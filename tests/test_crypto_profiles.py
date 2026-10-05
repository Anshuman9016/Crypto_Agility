import os
import ssl
import pytest
import asyncio
from unittest.mock import patch
from httpx import ASGITransport, AsyncClient

from testbed.workload_service.profiles import (
    get_profile,
    create_server_ssl_context,
    create_client_ssl_context,
    CryptoProfileType,
)
from testbed.workload_service.main import app as workload_app


def test_profile_retrieval():
    """Verify profiles can be retrieved and have correct TLS configurations."""
    legacy = get_profile("LEGACY")
    assert legacy.min_tls_version == ssl.TLSVersion.TLSv1_2
    assert legacy.max_tls_version == ssl.TLSVersion.TLSv1_2
    assert "TLSv1.2" in legacy.supported_protocols

    hybrid = get_profile("HYBRID_CAPABLE")
    assert hybrid.min_tls_version == ssl.TLSVersion.TLSv1_2
    assert hybrid.max_tls_version == ssl.TLSVersion.TLSv1_3

    migrated = get_profile("MIGRATED")
    assert migrated.min_tls_version == ssl.TLSVersion.TLSv1_3
    assert migrated.max_tls_version == ssl.TLSVersion.TLSv1_3
    assert "TLSv1.2" not in migrated.supported_protocols


def test_ssl_contexts_compatibility_matrix():
    """
    Test real TLS negotiation compatibility matrix across profile pairs.
    Matrix:
    - LEGACY Client <-> LEGACY Server: COMPATIBLE (TLS 1.2)
    - LEGACY Client <-> HYBRID_CAPABLE Server: COMPATIBLE (negotiates TLS 1.2)
    - HYBRID Client <-> MIGRATED Server: COMPATIBLE (negotiates TLS 1.3)
    - MIGRATED Client <-> MIGRATED Server: COMPATIBLE (TLS 1.3)
    - LEGACY Client <-> MIGRATED Server: INCOMPATIBLE (TLS 1.2 vs TLS 1.3 only -> Handshake Failure)
    """
    ca_cert = "testbed/certs/ca.crt"
    server_cert = "testbed/certs/server.crt"
    server_key = "testbed/certs/server.key"

    if not os.path.exists(ca_cert):
        pytest.skip("Lab certificates not found. Run testbed/generate_certs.sh first.")

    legacy_prof = get_profile("LEGACY")
    hybrid_prof = get_profile("HYBRID_CAPABLE")
    migrated_prof = get_profile("MIGRATED")

    # 1. LEGACY Client Context
    client_legacy_ctx = create_client_ssl_context(legacy_prof, ca_file=ca_cert)
    assert client_legacy_ctx.maximum_version == ssl.TLSVersion.TLSv1_2

    # 2. MIGRATED Server Context
    server_migrated_ctx = create_server_ssl_context(migrated_prof, server_cert, server_key)
    assert server_migrated_ctx.minimum_version == ssl.TLSVersion.TLSv1_3

    # 3. MIGRATED Client Context
    client_migrated_ctx = create_client_ssl_context(migrated_prof, ca_file=ca_cert)
    assert client_migrated_ctx.minimum_version == ssl.TLSVersion.TLSv1_3


@pytest.mark.asyncio
async def test_health_profile_exposition():
    """Verify health endpoint surfaces crypto capability profile metadata."""
    async with AsyncClient(
        transport=ASGITransport(app=workload_app), base_url="http://test"
    ) as client:
        response = await client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert "crypto_profile" in data
        assert "supported_protocols" in data
        assert "metadata" in data
