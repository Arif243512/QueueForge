from typing import Any

from pydantic import BaseModel, Field, ConfigDict

from queueforge.models import JobStatus


class JobCreate(BaseModel):
    """Validate incoming job submissions."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        min_length=1,
        max_length=100
    )

    payload: dict[str, Any] = Field(
        default_factory=dict
    )

    max_attempts: int = Field(
        default=3,
        ge=1,
        le=10
    )

    idempotency_key: str | None = Field(
        default=None,
        min_length=1,
        max_length=200
    )

    delay_seconds: float = Field(
        default=0,
        ge=0,
        le=86400
    )


class JobResponse(BaseModel):
    """Public representation of a stored job."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    payload: dict[str, Any]
    status: JobStatus

    attempts: int
    max_attempts: int

    created_at: float
    available_at: float
    completed_at: float | None

    idempotency_key: str | None
    result: Any = None
    last_error: str | None = None
