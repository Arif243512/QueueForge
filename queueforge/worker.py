
import logging
import time
from threading import Event

from queueforge.storage import JobStorage
from queueforge.registry import TaskRegistry


logger = logging.getLogger(__name__)


class Worker:
    """Executes background jobs using registered task handlers."""

    def __init__(
        self,
        storage: JobStorage,
        registry: TaskRegistry,
        poll_interval: float = 0.5
    ) -> None:
        if poll_interval <= 0:
            raise ValueError("poll_interval must be positive")

        self.storage = storage
        self.registry = registry
        self.poll_interval = poll_interval
        self._stop_event = Event()

    def run_once(self) -> bool:
        """Reserve and execute one job.

        Return False if no pending job is available.
        """

        job = self.storage.reserve_job()

        if job is None:
            return False

        logger.info(
            "Executing job %s (%s), attempt %d",
            job.id,
            job.name,
            job.attempts
        )

        try:
            handler = self.registry.get(job.name)
            handler(**job.payload)

        except Exception:
            logger.exception("Job %s failed", job.id)
            self.storage.fail_job(job.id)

        else:
            self.storage.complete_job(job.id)
            logger.info("Job %s completed", job.id)

        return True

    def run_forever(self) -> None:
        """Continuously process jobs until stopped."""

        logger.info("Worker started")

        while not self._stop_event.is_set():
            processed = self.run_once()

            if not processed:
                self._stop_event.wait(self.poll_interval)

        logger.info("Worker stopped")

    def stop(self) -> None:
        """Request graceful worker shutdown."""

        self._stop_event.set()
