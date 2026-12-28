
import time

from dataclasses import dataclass, field
from enum import Enum
from uuid import uuid4


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class Job:
    name: str
    payload: dict

    id: str = field(
        default_factory=lambda: str(uuid4())
    )

    status: JobStatus = JobStatus.PENDING

    attempts: int = 0
    max_attempts: int = 3

    created_at: float = field(default_factory=time.time)
    available_at: float = 0.0

    lease_until: float | None = None
    reservation_token: str | None = None

    last_error: str | None = None
    idempotency_key: str | None = None
    result: object = None
    completed_at: float | None = None

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError(
                "max_attempts must be at least 1"
            )
