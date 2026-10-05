import datetime
from typing import List, Optional, Dict, Any, Literal
from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Health check response payload schema."""

    status: Literal["healthy", "degraded", "unhealthy"] = Field(
        ..., description="Overall service status"
    )
    app_name: str = Field(..., description="Application name")
    version: str = Field(..., description="Application version")
    environment: str = Field(..., description="Current deployment environment")
    database_connected: bool = Field(
        ..., description="Database connectivity health indicator"
    )


# --- Discovery & Normalization Schemas ---


class ServiceEndpointSchema(BaseModel):
    port: int
    protocol: str = "TCP"
    path: str = "/"
    is_tls: bool = False


class CryptoObservationSchema(BaseModel):
    endpoint_url: str
    tls_version: Optional[str] = None
    cipher_suite: Optional[str] = None
    key_exchange: Optional[str] = None
    pqc_status: Optional[str] = None
    certificate_subject: Optional[str] = None
    certificate_issuer: Optional[str] = None
    certificate_expiry: Optional[str] = None
    supported_protocols: List[str] = Field(default_factory=list)
    raw_probe_data: Dict[str, Any] = Field(default_factory=dict)
    observed_at: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)


class DiscoveredServiceSchema(BaseModel):
    """Normalized representation of a discovered service workload."""

    name: str
    namespace: str
    workload_type: str = "Deployment"
    crypto_profile: str = "LEGACY"
    migration_state: str = "DISCOVERED"
    tls_enabled: bool = False
    criticality: str = "MEDIUM"
    labels: Dict[str, str] = Field(default_factory=dict)
    endpoints: List[ServiceEndpointSchema] = Field(default_factory=list)
    observations: List[CryptoObservationSchema] = Field(default_factory=list)
    downstream_dependencies: List[str] = Field(
        default_factory=list,
        description="Target endpoints or service names this service calls",
    )


class DiscoveryReportSchema(BaseModel):
    """Overall result of a discovery cycle across a target namespace/environment."""

    environment: str
    namespace: str
    timestamp: datetime.datetime = Field(default_factory=datetime.datetime.utcnow)
    discovered_count: int
    services: List[DiscoveredServiceSchema]


class ServiceInventoryResponse(BaseModel):
    """Inventory item response."""

    id: str
    environment_id: str
    name: str
    namespace: str
    workload_type: str
    crypto_profile: str
    migration_state: str
    tls_enabled: bool
    criticality: str
    labels: Dict[str, Any]
    endpoints: List[ServiceEndpointSchema] = Field(default_factory=list)
    observations: List[CryptoObservationSchema] = Field(default_factory=list)
    downstream_targets: List[str] = Field(default_factory=list)
    created_at: datetime.datetime
    updated_at: datetime.datetime

    class Config:
        from_attributes = True
