
from collections.abc import Callable
from typing import Any


class TaskRegistry:
    """Maps task names to executable Python functions."""

    def __init__(self) -> None:
        self._tasks: dict[str, Callable[..., Any]] = {}

    def register(
        self,
        name: str,
        handler: Callable[..., Any]
    ) -> None:
        """Register a new task handler."""

        if name in self._tasks:
            raise ValueError(f"Task already registered: {name}")

        if not callable(handler):
            raise TypeError("Handler must be callable")

        self._tasks[name] = handler

    def get(self, name: str) -> Callable[..., Any]:
        """Return the handler associated with a task name."""

        if name not in self._tasks:
            raise KeyError(f"Unknown task: {name}")

        return self._tasks[name]

    def contains(self, name: str) -> bool:
        """Check whether a task is registered."""

        return name in self._tasks

    def list_tasks(self) -> list[str]:
        """Return all registered task names."""

        return list(self._tasks)
