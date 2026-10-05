import logging
from typing import List, Optional
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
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
from crypto_agility.graph import (
    graph_engine,
    GraphAnalysisReport,
    ServiceImpactAnalysis,
    CytoscapeGraphElements,
)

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

# Enable CORS for React frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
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


# --- Dependency Graph REST Endpoints (M5) ---


@app.get(
    "/api/graph",
    response_model=GraphAnalysisReport,
    tags=["Dependency Graph"],
    summary="Analyze and Export Dependency Graph",
    description="Builds NetworkX DiGraph from inventory, performs cycle detection, topological ordering, and returns Cytoscape.js elements.",
)
def get_dependency_graph(db: Session = Depends(get_db)) -> GraphAnalysisReport:
    G = graph_engine.build_graph_from_db(db)
    return graph_engine.generate_full_report(G)


@app.get(
    "/api/graph/cytoscape",
    response_model=CytoscapeGraphElements,
    tags=["Dependency Graph"],
    summary="Get Cytoscape Elements Only",
)
def get_cytoscape_elements(db: Session = Depends(get_db)) -> CytoscapeGraphElements:
    G = graph_engine.build_graph_from_db(db)
    return graph_engine.export_cytoscape(G)


@app.get(
    "/api/graph/impact/{service_id}",
    response_model=ServiceImpactAnalysis,
    tags=["Dependency Graph"],
    summary="Service Impact Analysis",
    description="Returns all transitive upstream callers (affected by failure) and downstream dependencies for a specific service.",
)
def get_service_impact(
    service_id: str, db: Session = Depends(get_db)
) -> ServiceImpactAnalysis:
    G = graph_engine.build_graph_from_db(db)
    try:
        return graph_engine.analyze_service_impact(G, service_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
