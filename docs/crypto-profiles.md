# Cryptographic & TLS Capability Profiles

## 1. Profiles Overview
The Crypto-Agility testbed defines three capability profiles to simulate the progression of cryptographic migration across interconnected services:

| Profile Name | Minimum TLS | Maximum TLS | Supported Ciphers / KEX | PQC Readiness Status | Interoperability Scope |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`LEGACY`** | TLSv1.2 | TLSv1.2 | RSA-2048 / ECDHE-P256 | `NONE` | Interoperable with `LEGACY` & `HYBRID_CAPABLE`. Incompatible with `MIGRATED`. |
| **`HYBRID_CAPABLE`** | TLSv1.2 | TLSv1.3 | Hybrid X25519_Kyber768 + Classic ECDHE/RSA | `HYBRID_CAPABLE` | Universal dual-stack bridge. Interoperable with both `LEGACY` and `MIGRATED`. |
| **`MIGRATED`** | TLSv1.3 | TLSv1.3 | Strict TLS 1.3 Post-Quantum Ready (ML-KEM-768 simulation) | `PQC_MIGRATED` | Interoperable with `HYBRID_CAPABLE` & `MIGRATED`. **Rejects `LEGACY`**. |

---

## 2. Deterministic Incompatibility Scenario

### Topology
```text
client-service (LEGACY) ──> service-a (LEGACY) ──> service-b (MIGRATED)
```

### Problem Description
1. If `service-b` is prematurely migrated directly to `MIGRATED` (Strict TLS 1.3 only) while its upstream caller `service-a` is still running in `LEGACY` mode (TLS 1.2 only):
2. When `service-a` issues an HTTPS request to `service-b`, the TLS ClientHello offers maximum TLS version `TLSv1.2`.
3. The server (`service-b`) enforces minimum TLS version `TLSv1.3`.
4. The TLS Handshake fails deterministically with:
   ```text
   [SSL: UNSUPPORTED_PROTOCOL] or [SSL: PROTOCOL_VERSION] handshake failure
   ```
5. Prometheus counter `tls_handshake_failures_total` is incremented.

---

## 3. Safe Migration Sequence vs. Unsafe Sequence

### Unsafe Direct Migration (Causes Outage):
```text
service-b: LEGACY ──(Unsafe Leap)──> MIGRATED
[Outage: service-a fails to connect to service-b]
```

### Safe Dependency-Aware Migration:
```text
Step 1: Upgrade service-b: LEGACY ──> HYBRID_CAPABLE (Accepts 1.2 & 1.3)
Step 2: Upgrade service-a: LEGACY ──> HYBRID_CAPABLE (Negotiates 1.3 with service-b)
Step 3: Lock-down service-b: HYBRID_CAPABLE ──> MIGRATED (Strict 1.3)
Step 4: Lock-down service-a: HYBRID_CAPABLE ──> MIGRATED (Strict 1.3)
```

---

## 4. Environment Reset & Recovery
To reset any workload back to a baseline compatible state:
- Set environment variable `CRYPTO_PROFILE=LEGACY` (or `HYBRID_CAPABLE`).
- In Kubernetes: update the label and pod environment variable `CRYPTO_PROFILE`.
