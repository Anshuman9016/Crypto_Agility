import datetime
from datetime import timezone as _tz
import uuid
from sqlalchemy import (
    Column,
    String,
    Integer,
    Boolean,
    DateTime,
    ForeignKey,
    JSON,
    Text,
)
from sqlalchemy.orm import relationship
from crypto_agility.database import Base


def generate_uuid() -> str:
    return str(uuid.uuid4())


class Environment(Base):
    """Execution environment (e.g. kubernetes namespace, local docker compose)."""

    __tablename__ = "environments"

    id = Column(String, primary_key=True, default=generate_uuid)
    name = Column(String(100), unique=True, nullable=False)
    env_type = Column(String(50), default="kubernetes")  # kubernetes, docker, lab
    namespace = Column(String(100), default="crypto-testbed")
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(_tz.utc))
    updated_at = Column(DateTime, default=lambda: datetime.datetime.now(_tz.utc), onupdate=lambda: datetime.datetime.now(_tz.utc))

    services = relationship("Service", back_populates="environment", cascade="all, delete-orphan")


class Service(Base):
    """Workload service registered in the inventory."""

    __tablename__ = "services"

    id = Column(String, primary_key=True, default=generate_uuid)
    environment_id = Column(String, ForeignKey("environments.id"), nullable=False)
    name = Column(String(100), nullable=False)
    namespace = Column(String(100), nullable=False)
    workload_type = Column(String(50), default="Deployment")
    crypto_profile = Column(String(50), default="LEGACY")  # LEGACY, HYBRID_CAPABLE, MIGRATED
    migration_state = Column(String(50), default="DISCOVERED")
    tls_enabled = Column(Boolean, default=False)
    criticality = Column(String(20), default="MEDIUM")  # LOW, MEDIUM, HIGH, CRITICAL
    labels = Column(JSON, default=dict)
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(_tz.utc))
    updated_at = Column(DateTime, default=lambda: datetime.datetime.now(_tz.utc), onupdate=lambda: datetime.datetime.now(_tz.utc))

    environment = relationship("Environment", back_populates="services")
    endpoints = relationship("ServiceEndpoint", back_populates="service", cascade="all, delete-orphan")
    observations = relationship("CryptoObservation", back_populates="service", cascade="all, delete-orphan")
    state_transitions = relationship("StateTransitionHistory", back_populates="service", cascade="all, delete-orphan")
    dependencies = relationship(
        "Dependency",
        foreign_keys="Dependency.source_service_id",
        back_populates="source_service",
        cascade="all, delete-orphan",
    )


class ServiceEndpoint(Base):
    """Network endpoint exposed by a service."""

    __tablename__ = "service_endpoints"

    id = Column(String, primary_key=True, default=generate_uuid)
    service_id = Column(String, ForeignKey("services.id"), nullable=False)
    port = Column(Integer, nullable=False)
    protocol = Column(String(20), default="TCP")
    path = Column(String(100), default="/")
    is_tls = Column(Boolean, default=False)
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(_tz.utc))

    service = relationship("Service", back_populates="endpoints")


class CryptoObservation(Base):
    """Detailed cryptographic and TLS telemetry scanned from an endpoint or probe."""

    __tablename__ = "crypto_observations"

    id = Column(String, primary_key=True, default=generate_uuid)
    service_id = Column(String, ForeignKey("services.id"), nullable=False)
    endpoint_url = Column(String(255), nullable=False)
    tls_version = Column(String(50), nullable=True)
    cipher_suite = Column(String(100), nullable=True)
    key_exchange = Column(String(100), nullable=True)
    pqc_status = Column(String(50), nullable=True)
    certificate_subject = Column(String(255), nullable=True)
    certificate_issuer = Column(String(255), nullable=True)
    certificate_expiry = Column(String(100), nullable=True)
    supported_protocols = Column(JSON, default=list)
    raw_probe_data = Column(JSON, default=dict)
    observed_at = Column(DateTime, default=lambda: datetime.datetime.now(_tz.utc))

    service = relationship("Service", back_populates="observations")


class Dependency(Base):
    """Directed dependency link between two services (Source -> Target)."""

    __tablename__ = "dependencies"

    id = Column(String, primary_key=True, default=generate_uuid)
    source_service_id = Column(String, ForeignKey("services.id"), nullable=False)
    target_service_id = Column(String, ForeignKey("services.id"), nullable=False)
    target_endpoint = Column(String(255), nullable=False)
    protocol = Column(String(20), default="HTTP")
    is_tls = Column(Boolean, default=False)
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(_tz.utc))

    source_service = relationship("Service", foreign_keys=[source_service_id], back_populates="dependencies")
    target_service = relationship("Service", foreign_keys=[target_service_id])


class StateTransitionHistory(Base):
    """Persisted audit trail of state machine transitions per service."""

    __tablename__ = "state_transition_history"

    id = Column(String, primary_key=True, default=generate_uuid)
    service_id = Column(String, ForeignKey("services.id"), nullable=False)
    from_state = Column(String(50), nullable=False)
    to_state = Column(String(50), nullable=False)
    reason = Column(String(255), nullable=True)
    timestamp = Column(DateTime, default=lambda: datetime.datetime.now(_tz.utc))

    service = relationship("Service", back_populates="state_transitions")
