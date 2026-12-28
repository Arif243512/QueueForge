
from dataclasses import dataclass


@dataclass(frozen=True)
class RetryPolicy:
    """Calculate exponential retry delays."""

    base_delay: float = 2.0
    max_delay: float = 60.0

    def __post_init__(self) -> None:
        if self.base_delay < 0:
            raise ValueError("base_delay cannot be negative")

        if self.max_delay < self.base_delay:
            raise ValueError(
                "max_delay must be >= base_delay"
            )

    def delay(self, attempts: int) -> float:
        if attempts < 1:
            raise ValueError("attempts must be positive")

        return min(
            self.base_delay * 2 ** (attempts - 1),
            self.max_delay
        )
