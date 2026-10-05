"""
Workload Service Application for Crypto-Agility Testbed.

Supports TLS profiles:
- LEGACY (TLS 1.2 only)
- HYBRID_CAPABLE (TLS 1.2 & TLS 1.3)
- MIGRATED (TLS 1.3 only)

Exposes:
- /health: Health & crypto profile metadata
- /api: Main API performing chained downstream calls
- /metrics: Prometheus metrics endpoint
"""

import os
import json
import time
import logging
from typing import List, Dict, Any, Optional
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Response, Request
from prometheus_client import (
    Counter,
    Histogram,
    generate_latest,
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
)

from testbed.workload_service.profiles import (
    get_profile,
    create_client_ssl_context,
    create_server_ssl_context,
    CryptoProfileType,
)

# Configuration from Environment Variables
SERVICE_NAME = os.getenv("SERVICE_NAME", "workload-service")
SERVICE_PORT = int(os.getenv("PORT", "8080"))
CRYPTO_PROFILE_NAME = os.getenv("CRYPTO_PROFILE", "LEGACY")
TLS_ENABLED = os.getenv("TLS_ENABLED", "false").lower() == "true"
CA_CERT_PATH = os.getenv("CA_CERT_PATH", "testbed/certs/ca.crt")
DOWNSTREAM_URLS_RAW = os.getenv("DOWNSTREAM_URLS", "")

# Load crypto profile definition
crypto_profile = get_profile(CRYPTO_PROFILE_NAME)

# Parse comma-separated downstream URLs
DOWNSTREAM_URLS: List[str] = [
    url.strip() for url in DOWNSTREAM_URLS_RAW.split(",") if url.strip()
]

# Configure Logging
logging.basicConfig(
    level=logging.INFO,
    format=f"%(asctime)s [{SERVICE_NAME}] [%(levelname)s]: %(message)s",
)
logger = logging.getLogger(SERVICE_NAME)

# Prometheus Metrics
REGISTRY = CollectorRegistry(auto_describe=True)

REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests received",
    ["method", "endpoint", "status_code"],
    registry=REGISTRY,
)

REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["endpoint"],
    registry=REGISTRY,
)

DOWNSTREAM_REQUEST_COUNT = Counter(
    "downstream_requests_total",
    "Total downstream HTTP requests issued",
    ["target_service", "status", "crypto_profile"],
    registry=REGISTRY,
)

TLS_HANDSHAKE_FAILURES = Counter(
    "tls_handshake_failures_total",
    "Total TLS handshake and crypto negotiation failures",
    ["target_service", "reason"],
    registry=REGISTRY,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(
        f"Starting {SERVICE_NAME} on port {SERVICE_PORT} [Profile: {crypto_profile.profile_type.value}, TLS: {TLS_ENABLED}]"
    )
    yield
    logger.info(f"Stopping {SERVICE_NAME}")


app = FastAPI(
    title=f"Workload Service: {SERVICE_NAME}",
    version="1.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    start_time = time.time()
    endpoint = request.url.path
    status_code = 500

    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        duration = time.time() - start_time
        REQUEST_COUNT.labels(
            method=request.method,
            endpoint=endpoint,
            status_code=str(status_code),
        ).inc()
        REQUEST_DURATION.labels(endpoint=endpoint).observe(duration)


@app.get("/health", summary="Health Check")
async def health():
    """Returns the operational status and cryptographic capabilities of the service."""
    return {
        "status": "healthy",
        "service": SERVICE_NAME,
        "crypto_profile": crypto_profile.profile_type.value,
        "tls_enabled": TLS_ENABLED,
        "supported_protocols": list(crypto_profile.supported_protocols),
        "metadata": crypto_profile.metadata,
        "timestamp": time.time(),
    }


@app.get("/metrics", summary="Prometheus Metrics")
async def metrics():
    """Exposes Prometheus telemetry for request counts, latencies, and TLS negotiation failures."""
    return Response(content=generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)


@app.get("/api", summary="Workload API Endpoint")
async def handle_api() -> Dict[str, Any]:
    """
    Main workload endpoint.
    Performs local work and chains requests to downstream dependencies using the configured client SSL context.
    """
    downstream_responses = []

    if DOWNSTREAM_URLS:
        # Build client SSL context matching this service's profile
        client_ssl_context = None
        if TLS_ENABLED or any(url.startswith("https://") for url in DOWNSTREAM_URLS):
            ca_path = CA_CERT_PATH if os.path.exists(CA_CERT_PATH) else None
            client_ssl_context = create_client_ssl_context(
                crypto_profile, ca_file=ca_path, verify=bool(ca_path)
            )

        async with httpx.AsyncClient(
            verify=client_ssl_context if client_ssl_context else True,
            timeout=5.0,
        ) as client:
            for url in DOWNSTREAM_URLS:
                target_name = url.split("/")[2] if "://" in url else url
                try:
                    resp = await client.get(url)
                    success = resp.status_code == 200
                    DOWNSTREAM_REQUEST_COUNT.labels(
                        target_service=target_name,
                        status="success" if success else "error",
                        crypto_profile=crypto_profile.profile_type.value,
                    ).inc()

                    try:
                        resp_data = resp.json()
                    except Exception:
                        resp_data = resp.text

                    downstream_responses.append(
                        {
                            "target": url,
                            "status_code": resp.status_code,
                            "data": resp_data,
                            "success": success,
                        }
                    )
                except Exception as exc:
                    err_msg = str(exc)
                    logger.error(f"Downstream call to {url} failed: {err_msg}")
                    
                    # Track TLS/SSL specific errors in Prometheus
                    if "SSL" in err_msg or "tls" in err_msg.lower() or "handshake" in err_msg.lower() or "alert" in err_msg.lower():
                        TLS_HANDSHAKE_FAILURES.labels(
                            target_service=target_name,
                            reason="tls_version_or_cipher_mismatch",
                        ).inc()

                    DOWNSTREAM_REQUEST_COUNT.labels(
                        target_service=target_name,
                        status="failed",
                        crypto_profile=crypto_profile.profile_type.value,
                    ).inc()

                    downstream_responses.append(
                        {
                            "target": url,
                            "status_code": None,
                            "error": err_msg,
                            "success": False,
                        }
                    )

    return {
        "service": SERVICE_NAME,
        "crypto_profile": crypto_profile.profile_type.value,
        "status": "ok",
        "timestamp": time.time(),
        "downstream_count": len(DOWNSTREAM_URLS),
        "downstream_results": downstream_responses,
    }


if __name__ == "__main__":
    import uvicorn

    cert_file = os.getenv("SERVER_CERT_PATH", "testbed/certs/server.crt")
    key_file = os.getenv("SERVER_KEY_PATH", "testbed/certs/server.key")

    ssl_context = None
    if TLS_ENABLED and os.path.exists(cert_file) and os.path.exists(key_file):
        ssl_context = create_server_ssl_context(
            crypto_profile, cert_file=cert_file, key_file=key_file
        )

    # Note: Uvicorn can accept ssl_context object or ssl_keyfile/ssl_certfile + ssl_version
    # Passing the exact configured SSLContext enforces the profile's min/max TLS versions directly
    if ssl_context:
        # Pass TLS version constraints to uvicorn config
        ssl_version = (
            ssl.PROTOCOL_TLS_SERVER
            if hasattr(ssl, "PROTOCOL_TLS_SERVER")
            else ssl.PROTOCOL_TLS
        )
        uvicorn.run(
            app,
            host="0.0.0.0",
            port=SERVICE_PORT,
            ssl_keyfile=key_file,
            ssl_certfile=cert_file,
            ssl_ciphers=crypto_profile.ciphers if crypto_profile.profile_type == CryptoProfileType.LEGACY else "DEFAULT",
            ssl_version=ssl.PROTOCOL_TLSv1_2 if crypto_profile.profile_type == CryptoProfileType.LEGACY else ssl_version,
        )
    else:
        uvicorn.run(
            app,
            host="0.0.0.0",
            port=SERVICE_PORT,
        )
