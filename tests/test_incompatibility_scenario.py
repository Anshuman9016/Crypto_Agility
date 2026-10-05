"""
Integration test demonstrating deterministic TLS compatibility & incompatibility.

Topology Under Test:
  service-a (LEGACY) -> service-b (MIGRATED / Strict TLS 1.3)

Expectation:
  - When service-b is configured as HYBRID_CAPABLE (TLS 1.2 + TLS 1.3):
    LEGACY client (TLS 1.2 only) -> HYBRID server SUCCEEDS.
  - When service-b is migrated to MIGRATED (TLS 1.3 only):
    LEGACY client (TLS 1.2 only) -> MIGRATED server FAILS deterministically during TLS Handshake.
  - When service-a is migrated to MIGRATED (TLS 1.3 only):
    MIGRATED client -> MIGRATED server SUCCEEDS.
"""

import os
import ssl
import pytest
import asyncio
import socket
from testbed.workload_service.profiles import (
    get_profile,
    create_client_ssl_context,
    create_server_ssl_context,
    CryptoProfileType,
)


def start_tls_socket_server(port: int, profile_name: str, shutdown_event):
    """Simple TLS socket listener implementing exact profile SSLContext."""
    profile = get_profile(profile_name)
    server_ctx = create_server_ssl_context(
        profile,
        cert_file="testbed/certs/server.crt",
        key_file="testbed/certs/server.key",
    )

    bind_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    bind_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    bind_sock.bind(("127.0.0.1", port))
    bind_sock.listen(5)
    bind_sock.settimeout(0.5)

    with server_ctx.wrap_socket(bind_sock, server_side=True) as tls_server:
        while not shutdown_event.is_set():
            try:
                conn, _ = tls_server.accept()
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")
                conn.close()
            except socket.timeout:
                continue
            except ssl.SSLError:
                # Expected when client version is incompatible
                continue
            except Exception:
                break


def test_deterministic_tls_incompatibility_and_recovery():
    """
    Demonstrates deterministic failure:
    - LEGACY Client (TLS 1.2 only) connects to MIGRATED Server (TLS 1.3 only) -> FAILS
    - LEGACY Client (TLS 1.2 only) connects to HYBRID Server (TLS 1.2 + 1.3) -> SUCCEEDS
    - MIGRATED Client (TLS 1.3 only) connects to MIGRATED Server (TLS 1.3 only) -> SUCCEEDS
    """
    import threading
    import time

    ca_file = "testbed/certs/ca.crt"
    if not os.path.exists(ca_file):
        pytest.skip("Lab certs missing. Run testbed/generate_certs.sh")

    port_migrated = 9553
    port_hybrid = 9554

    shutdown_event = threading.Event()
    t_migrated = threading.Thread(
        target=start_tls_socket_server,
        args=(port_migrated, "MIGRATED", shutdown_event),
        daemon=True,
    )
    t_hybrid = threading.Thread(
        target=start_tls_socket_server,
        args=(port_hybrid, "HYBRID_CAPABLE", shutdown_event),
        daemon=True,
    )

    t_migrated.start()
    t_hybrid.start()
    time.sleep(0.3)

    try:
        legacy_prof = get_profile("LEGACY")
        migrated_prof = get_profile("MIGRATED")

        legacy_ctx = create_client_ssl_context(legacy_prof, ca_file=ca_file)
        migrated_ctx = create_client_ssl_context(migrated_prof, ca_file=ca_file)

        # 1. Compatible: LEGACY Client -> HYBRID Server (Negotiates TLS 1.2)
        with socket.create_connection(("127.0.0.1", port_hybrid)) as sock:
            with legacy_ctx.wrap_socket(sock, server_hostname="localhost") as tls_client:
                assert tls_client.version() == "TLSv1.2"

        # 2. INCOMPATIBLE: LEGACY Client (TLS 1.2 max) -> MIGRATED Server (TLS 1.3 min)
        # MUST fail deterministically with SSLError (Protocol Version / Unsupported Protocol)
        incompatibility_detected = False
        try:
            with socket.create_connection(("127.0.0.1", port_migrated)) as sock:
                with legacy_ctx.wrap_socket(sock, server_hostname="localhost") as tls_client:
                    pass
        except ssl.SSLError as exc:
            incompatibility_detected = True
            assert any(
                term in str(exc).lower()
                for term in ["unsupported protocol", "alert", "version", "handshake", "wrong"]
            )

        assert incompatibility_detected is True, (
            "Deterministic incompatibility failure did not trigger! "
            "A TLS 1.2-only client MUST NOT be able to establish a handshake with a TLS 1.3-only server."
        )

        # 3. Compatible: MIGRATED Client -> MIGRATED Server (Negotiates TLS 1.3)
        with socket.create_connection(("127.0.0.1", port_migrated)) as sock:
            with migrated_ctx.wrap_socket(sock, server_hostname="localhost") as tls_client:
                assert tls_client.version() == "TLSv1.3"

    finally:
        shutdown_event.set()
        t_migrated.join(timeout=1.0)
        t_hybrid.join(timeout=1.0)
