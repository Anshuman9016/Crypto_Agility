"""
Cryptographic and TLS Capability Profiles for Crypto-Agility Testbed.

Defines the three standard profiles:
1. LEGACY: TLS 1.2 required, legacy RSA/ECDSA cipher suites only. Rejects TLS 1.3 / PQC-only connections.
2. HYBRID_CAPABLE: TLS 1.2 or TLS 1.3 accepted. Supports hybrid key-exchange simulation and legacy fallbacks.
3. MIGRATED: Strict TLS 1.3 only, modern/PQC-ready key exchange simulation only. Rejects TLS 1.2 / Legacy clients.
"""

import ssl
from dataclasses import dataclass
from typing import Dict, List, Optional, Set
from enum import Enum


class CryptoProfileType(str, Enum):
    LEGACY = "LEGACY"
    HYBRID_CAPABLE = "HYBRID_CAPABLE"
    MIGRATED = "MIGRATED"


@dataclass(frozen=True)
class ProfileDefinition:
    profile_type: CryptoProfileType
    min_tls_version: ssl.TLSVersion
    max_tls_version: ssl.TLSVersion
    ciphers: str
    supported_protocols: Set[str]
    description: str
    metadata: Dict[str, str]


PROFILES: Dict[CryptoProfileType, ProfileDefinition] = {
    CryptoProfileType.LEGACY: ProfileDefinition(
        profile_type=CryptoProfileType.LEGACY,
        min_tls_version=ssl.TLSVersion.TLSv1_2,
        max_tls_version=ssl.TLSVersion.TLSv1_2,
        # Restrict to TLS 1.2 ciphers (RSA/ECDHE)
        ciphers="ECDHE-RSA-AES128-GCM-SHA256:ECDHE-RSA-AES256-GCM-SHA384:AES128-GCM-SHA256:AES256-GCM-SHA384",
        supported_protocols={"TLSv1.2"},
        description="Legacy cryptographic profile (TLS 1.2 only, classic RSA key exchange). Incompatible with MIGRATED (TLS 1.3 only).",
        metadata={
            "key_exchange": "RSA-2048 / ECDHE-P256",
            "pqc_status": "NONE",
            "tls_version": "TLSv1.2",
        },
    ),
    CryptoProfileType.HYBRID_CAPABLE: ProfileDefinition(
        profile_type=CryptoProfileType.HYBRID_CAPABLE,
        min_tls_version=ssl.TLSVersion.TLSv1_2,
        max_tls_version=ssl.TLSVersion.TLSv1_3,
        ciphers="DEFAULT",
        supported_protocols={"TLSv1.2", "TLSv1.3"},
        description="Dual-stack / hybrid-capable profile (Accepts both TLS 1.2 and TLS 1.3). Interoperable with both LEGACY and MIGRATED.",
        metadata={
            "key_exchange": "Hybrid X25519_Kyber768 / ECDHE / RSA",
            "pqc_status": "HYBRID_CAPABLE",
            "tls_version": "TLSv1.2+TLSv1.3",
        },
    ),
    CryptoProfileType.MIGRATED: ProfileDefinition(
        profile_type=CryptoProfileType.MIGRATED,
        min_tls_version=ssl.TLSVersion.TLSv1_3,
        max_tls_version=ssl.TLSVersion.TLSv1_3,
        ciphers="TLS_AES_256_GCM_SHA384:TLS_CHACHA20_POLY1305_SHA256:TLS_AES_128_GCM_SHA256",
        supported_protocols={"TLSv1.3"},
        description="Migrated Post-Quantum ready profile (Strict TLS 1.3 only). Rejects TLS 1.2 clients.",
        metadata={
            "key_exchange": "ML-KEM-768 / X25519_Kyber768 (PQC Ready)",
            "pqc_status": "PQC_MIGRATED",
            "tls_version": "TLSv1.3",
        },
    ),
}


def get_profile(profile_name: str) -> ProfileDefinition:
    """Retrieves profile definition by string name (case-insensitive)."""
    clean_name = profile_name.strip().upper()
    try:
        return PROFILES[CryptoProfileType(clean_name)]
    except KeyError:
        raise ValueError(f"Unknown crypto profile '{profile_name}'. Must be one of {[p.value for p in CryptoProfileType]}")


def create_server_ssl_context(
    profile: ProfileDefinition,
    cert_file: str,
    key_file: str,
) -> ssl.SSLContext:
    """Creates a server-side SSLContext adhering to the crypto profile."""
    ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ctx.load_cert_chain(certfile=cert_file, keyfile=key_file)
    ctx.minimum_version = profile.min_tls_version
    ctx.maximum_version = profile.max_tls_version

    if profile.profile_type == CryptoProfileType.LEGACY:
        ctx.set_ciphers(profile.ciphers)
    return ctx


def create_client_ssl_context(
    profile: ProfileDefinition,
    ca_file: Optional[str] = None,
    verify: bool = True,
) -> ssl.SSLContext:
    """Creates a client-side SSLContext adhering to the crypto profile."""
    if verify and ca_file:
        ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=ca_file)
    else:
        ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
        if not verify:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE

    ctx.minimum_version = profile.min_tls_version
    ctx.maximum_version = profile.max_tls_version

    if profile.profile_type == CryptoProfileType.LEGACY:
        ctx.set_ciphers(profile.ciphers)
    return ctx
