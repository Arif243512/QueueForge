from queueforge.csv_processor import analyze_csv
import time
import math

from queueforge.registry import TaskRegistry


def add(a: float, b: float) -> float:
    """Add two numbers."""

    return a + b


def calculate_statistics(
    values: list[float]
) -> dict:
    """Calculate descriptive statistics."""

    if not values:
        raise ValueError("Values cannot be empty")

    if not all(math.isfinite(value) for value in values):
        raise ValueError("Values must be finite")

    mean = sum(values) / len(values)

    variance = sum(
        (value - mean) ** 2
        for value in values
    ) / len(values)

    return {
        "count": len(values),
        "mean": mean,
        "min": min(values),
        "max": max(values),
        "variance": variance,
        "standard_deviation": math.sqrt(variance)
    }


def delayed_task(seconds: float) -> dict:
    """Simulate a bounded long-running task."""

    if not math.isfinite(seconds) or not 0 <= seconds <= 30:
        raise ValueError(
            "Delay must be between 0 and 30 seconds"
        )

    time.sleep(seconds)

    return {
        "message": "Task completed",
        "duration": seconds
    }


def failing_task() -> None:
    """Demonstrate automatic retries."""

    raise RuntimeError("Simulated task failure")


def create_registry() -> TaskRegistry:
    """Create the default task registry."""

    registry = TaskRegistry()

    registry.register("add", add)

    registry.register(
        "calculate_statistics",
        calculate_statistics
    )

    registry.register("delayed_task", delayed_task)
    registry.register("failing_task", failing_task)

    registry.register("analyze_csv", analyze_csv)

    return registry
