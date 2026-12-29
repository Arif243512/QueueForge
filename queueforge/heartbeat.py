
import logging
import math

from threading import Event, Thread

from queueforge.storage import JobStorage


logger = logging.getLogger(__name__)


class LeaseHeartbeat:
    """Periodically renew a worker's job reservation."""

    def __init__(
        self,
        storage: JobStorage,
        job_id: str,
        token: str,
        lease_seconds: float,
        interval: float | None = None
    ) -> None:

        if not math.isfinite(lease_seconds) or lease_seconds <= 0:
            raise ValueError("Lease duration must be positive")

        self.storage = storage
        self.job_id = job_id
        self.token = token
        self.lease_seconds = lease_seconds

        self.interval = (
            lease_seconds / 3
            if interval is None
            else interval
        )

        if not 0 < self.interval < lease_seconds:
            raise ValueError("Invalid heartbeat interval")

        self._stop_event = Event()
        self._lease_lost = Event()

        self._thread = Thread(
            target=self._run,
            name=f"heartbeat-{job_id}",
            daemon=True
        )

    @property
    def lease_lost(self) -> bool:
        """Return whether ownership could no longer be confirmed."""

        return self._lease_lost.is_set()

    def start(self) -> None:
        """Start the heartbeat thread."""

        self._thread.start()

    def stop(self) -> None:
        """Stop the heartbeat and wait for thread termination."""

        self._stop_event.set()
        self._thread.join()

    def _run(self) -> None:
        """Renew the lease until stopped or ownership is lost."""

        while not self._stop_event.wait(self.interval):

            try:
                renewed = self.storage.renew_lease(
                    job_id=self.job_id,
                    token=self.token,
                    lease_seconds=self.lease_seconds
                )

            except Exception:
                logger.exception(
                    "Heartbeat failed for job %s",
                    self.job_id
                )

                self._lease_lost.set()
                return

            if not renewed:

                logger.warning(
                    "Lease lost for job %s",
                    self.job_id
                )

                self._lease_lost.set()
                return

            logger.debug(
                "Lease renewed for job %s",
                self.job_id
            )
