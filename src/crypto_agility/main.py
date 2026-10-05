import logging
from typing import List, Optional
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from crypto_agility.config import settings
from crypto_agility.database import check_db_health, get_db, Base, engine
from crypto_agility.models import Environment, Service, ServiceEndpoint, CryptoObservation, Dependency
from crypto_agility.schemas import (
    HealthResponse,
    DiscoveryReportSchema,
    ServiceInventoryResponse,
)
from crypto_agility.discovery import discovery_engine
from crypto_agility.inventory import inventory_service

# Configure basic logging
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("crypto_agility")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager for startup and shutdown hooks."""
    logger.info(
        f"Starting {settings.APP_NAME} v{settings.APP_VERSION} ({settings.ENVIRONMENT})"
    )
    # Attempt to initialize schema if DB is accessible
    try:
        if check_db_health():
            Base.metadata.create_all(bind=engine)
    except Exception as exc:
        logger.warning(f"Skipping startup table auto-creation: {exc}")
    yield
    logger.info(f"Shutting down {settings.APP_NAME}")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Dependency-aware closed-loop cryptographic and TLS migration orchestrator.",
    lifespan=lifespan,
)


@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["System"],
    summary="System Health Check",
)
def get_health() -> HealthResponse:
    db_ok = check_db_health()
    status = "healthy" if db_ok else "degraded"

    return HealthResponse(
        status=status,
        app_name=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
        database_connected=db_ok,
    )


@app.get("/", tags=["System"], summary="Root status")
def root():
    return {
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "online",
        "docs": "/docs",
    }


# --- Discovery & Inventory REST Endpoints (M4) ---


@app.post(
    "/api/discovery/trigger",
    response_model=DiscoveryReportSchema,
    tags=["Discovery"],
    summary="Trigger Service & TLS Discovery",
    description="Scans the Kubernetes cluster/testbed for workloads, cryptographic profiles, and dependencies.",
)
def trigger_discovery(
    namespace: str = Query("crypto-testbed", description="Target Kubernetes namespace"),
    environment: str = Query("local-k8s", description="Environment identifier"),
    persist: bool = Query(True, description="Whether to persist results into PostgreSQL inventory"),
    db: Session = Depends(get_db),
) -> DiscoveryReportSchema:
    report = discovery_engine.discover_all(
        namespace=namespace, environment_name=environment
    )

    if persist:
        inventory_service.sync_discovery_report(db, report)

    return report


@app.get(
    "/api/inventory/services",
    response_model=List[ServiceInventoryResponse],
    tags=["Inventory"],
    summary="List Discovered Service Inventory",
    description="Retrieves all registered services, their crypto profiles, endpoints, and downstream dependencies.",
)
def list_inventory(db: Session = Depends(get_db)) -> List[ServiceInventoryResponse]:
    return inventory_service.list_services(db)


@app.get(
    "/api/inventory/services/{service_id}",
    response_model=ServiceInventoryResponse,
    tags=["Inventory"],
    summary="Get Service Inventory Details",
)
def get_service_inventory(
    service_id: str, db: Session = Depends(get_db)
) -> ServiceInventoryResponse:
    svc = inventory_service.get_service_by_id(db, service_id)
    if not svc:
        raise HTTPException(status_code=404, detail=f"Service '{service_id}' not found in inventory")
    return svc
