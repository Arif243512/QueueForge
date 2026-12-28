import json
import logging

from threading import Event

from queueforge.storage import JobStorage
from queueforge.registry import TaskRegistry
from queueforge.retry import RetryPolicy


logger = logging.getLogger(__name__)


class Worker:
    """Execute jobs with retries and crash recovery."""

    def __init__(
        self,
        storage: JobStorage,
        registry: TaskRegistry,
        poll_interval: float = 0.5,
        lease_seconds: float = 60.0,
        retry_policy: RetryPolicy | None = None
    ) -> None:

        if poll_interval <= 0:
            raise ValueError("Invalid poll interval")

        if lease_seconds <= 0:
            raise ValueError("Invalid lease duration")

        self.storage = storage
        self.registry = registry
        self.poll_interval = poll_interval
        self.lease_seconds = lease_seconds
        self.retry_policy = retry_policy or RetryPolicy()

        self._stop_event = Event()

    def run_once(self) -> bool:
        recovered = self.storage.recover_expired_jobs()

        if recovered:
            logger.warning(
                "Recovered %d expired jobs",
                recovered
            )

        job = self.storage.reserve_job(self.lease_seconds)

        if job is None:
            return False

        token = job.reservation_token
        assert token is not None

        logger.info(
            "Executing %s, attempt %d/%d",
            job.id,
            job.attempts,
            job.max_attempts
        )

        try:
            handler = self.registry.get(job.name)
            result = handler(**job.payload)

            json.dumps(result, allow_nan=False)

        except Exception as exc:
            delay = self.retry_policy.delay(job.attempts)

            updated = self.storage.fail_job(
                job_id=job.id,
                token=token,
                error=str(exc),
                retry_delay=delay
            )

            logger.exception("Job %s failed", job.id)

            if not updated:
                logger.warning(
                    "Failure rejected: expired reservation"
                )

        else:
            updated = self.storage.complete_job(
                job.id,
                token,
                result=result   
            )

            if updated:
                logger.info("Job %s completed", job.id)
            else:
                logger.warning(
                    "Completion rejected: expired reservation"
                )

        return True

    def run_forever(self) -> None:
        logger.info("Worker started")

        while not self._stop_event.is_set():
            if not self.run_once():
                self._stop_event.wait(self.poll_interval)

        logger.info("Worker stopped")

    def stop(self) -> None:
        self._stop_event.set()

