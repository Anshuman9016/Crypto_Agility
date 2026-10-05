from pydantic import BaseModel, Field
from typing import Literal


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
