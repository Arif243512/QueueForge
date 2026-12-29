
import json
import logging
import math

from threading import Event

from queueforge.storage import JobStorage
from queueforge.registry import TaskRegistry
from queueforge.retry import RetryPolicy
from queueforge.heartbeat import LeaseHeartbeat


logger = logging.getLogger(__name__)


class Worker:

    def __init__(
        self,
        storage: JobStorage,
        registry: TaskRegistry,
        poll_interval: float = 0.5,
        lease_seconds: float = 60.0,
        retry_policy: RetryPolicy | None = None,
        enable_heartbeat: bool = True
    ) -> None:

        if not math.isfinite(poll_interval) or poll_interval <= 0:
            raise ValueError("Poll interval must be positive")

        if not math.isfinite(lease_seconds) or lease_seconds <= 0:
            raise ValueError("Lease duration must be positive")

        self.storage = storage
        self.registry = registry
        self.poll_interval = poll_interval
        self.lease_seconds = lease_seconds

        self.retry_policy = (
            retry_policy
            if retry_policy is not None
            else RetryPolicy()
        )

        self.enable_heartbeat = enable_heartbeat

        self._stop_event = Event()

    def run_once(self) -> bool:
        """Reserve and execute one available job."""

        recovered = self.storage.recover_expired_jobs()

        if recovered:
            logger.info(
                "Recovered %s expired jobs",
                recovered
            )

        job = self.storage.reserve_job(
            lease_seconds=self.lease_seconds
        )

        if job is None:
            return False

        token = job.reservation_token

        assert token is not None

        logger.info(
            "Executing job %s (%s), attempt %s",
            job.id,
            job.name,
            job.attempts
        )

        heartbeat = None

        if self.enable_heartbeat:

            heartbeat = LeaseHeartbeat(
                storage=self.storage,
                job_id=job.id,
                token=token,
                lease_seconds=self.lease_seconds
            )

            heartbeat.start()

        try:

            try:
                handler = self.registry.get(job.name)

                result = handler(**job.payload)

                json.dumps(result, allow_nan=False)

            except Exception as exc:

                if heartbeat is not None and heartbeat.lease_lost:

                    logger.warning(
                        "Discarding failure from stale worker: %s",
                        job.id
                    )

                    return True

                delay = self.retry_policy.delay(
                    job.attempts
                )

                updated = self.storage.fail_job(
                    job_id=job.id,
                    token=token,
                    error=str(exc),
                    retry_delay=delay
                )

                logger.exception(
                    "Job failed: %s",
                    job.id
                )

                if not updated:
                    logger.warning(
                        "Failure update rejected: %s",
                        job.id
                    )

            else:

                if heartbeat is not None and heartbeat.lease_lost:

                    logger.warning(
                        "Discarding result from stale worker: %s",
                        job.id
                    )

                    return True

                updated = self.storage.complete_job(
                    job_id=job.id,
                    token=token,
                    result=result
                )

                if updated:
                    logger.info(
                        "Job completed: %s",
                        job.id
                    )

                else:
                    logger.warning(
                        "Completion rejected: %s",
                        job.id
                    )

        finally:

            if heartbeat is not None:
                heartbeat.stop()

        return True

    def run_forever(self) -> None:
        """Continuously process available jobs."""

        logger.info("Worker started")

        while not self._stop_event.is_set():

            processed = self.run_once()

            if not processed:
                self._stop_event.wait(
                    self.poll_interval
                )

        logger.info("Worker stopped")

    def stop(self) -> None:
        """Request worker shutdown."""

        self._stop_event.set()
