
import time

from threading import Event
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from queueforge.models import Job, JobStatus
from queueforge.storage import JobStorage
from queueforge.registry import TaskRegistry
from queueforge.worker import Worker
from queueforge.heartbeat import LeaseHeartbeat


def test_renew_active_lease(tmp_path):

    storage = JobStorage(
        str(tmp_path / "test.db")
    )

    job = Job(name="task", payload={})

    storage.enqueue(job)

    with patch(
        "queueforge.storage.time.time",
        return_value=100
    ):
        reserved = storage.reserve_job(
            lease_seconds=10
        )

    with patch(
        "queueforge.storage.time.time",
        return_value=105
    ):
        renewed = storage.renew_lease(
            reserved.id,
            reserved.reservation_token,
            lease_seconds=10
        )

    assert renewed is True

    updated = storage.get_job(job.id)

    assert updated.lease_until == 115


def test_wrong_token_cannot_renew(tmp_path):

    storage = JobStorage(
        str(tmp_path / "test.db")
    )

    job = Job(name="task", payload={})

    storage.enqueue(job)

    storage.reserve_job()

    assert storage.renew_lease(
        job.id,
        "invalid-token"
    ) is False


def test_expired_lease_cannot_renew(tmp_path):

    storage = JobStorage(
        str(tmp_path / "test.db")
    )

    job = Job(name="task", payload={})

    storage.enqueue(job)

    with patch(
        "queueforge.storage.time.time",
        return_value=100
    ):
        reserved = storage.reserve_job(
            lease_seconds=10
        )

    with patch(
        "queueforge.storage.time.time",
        return_value=111
    ):
        renewed = storage.renew_lease(
            reserved.id,
            reserved.reservation_token
        )

    assert renewed is False


def test_completed_job_cannot_renew(tmp_path):

    storage = JobStorage(
        str(tmp_path / "test.db")
    )

    job = Job(name="task", payload={})

    storage.enqueue(job)

    reserved = storage.reserve_job()

    token = reserved.reservation_token

    assert storage.complete_job(
        job.id,
        token
    ) is True

    assert storage.renew_lease(
        job.id,
        token
    ) is False


def test_heartbeat_renews_lease(tmp_path):

    storage = JobStorage(
        str(tmp_path / "test.db")
    )

    job = Job(name="task", payload={})

    storage.enqueue(job)

    reserved = storage.reserve_job(
        lease_seconds=5
    )

    renewed = Event()

    original_renew = storage.renew_lease

    def observed_renew(*args, **kwargs):

        result = original_renew(*args, **kwargs)

        if result:
            renewed.set()

        return result

    with patch.object(
        storage,
        "renew_lease",
        side_effect=observed_renew
    ):

        heartbeat = LeaseHeartbeat(
            storage,
            reserved.id,
            reserved.reservation_token,
            lease_seconds=5,
            interval=0.05
        )

        heartbeat.start()

        try:
            assert renewed.wait(timeout=3)

        finally:
            heartbeat.stop()

    updated = storage.get_job(job.id)

    assert updated.lease_until > reserved.lease_until

    assert heartbeat.lease_lost is False


def test_long_task_with_heartbeat(tmp_path):

    storage = JobStorage(
        str(tmp_path / "test.db")
    )

    registry = TaskRegistry()

    started = Event()
    finished = Event()

    def slow_task():

        started.set()

        if not finished.wait(timeout=10):
            raise RuntimeError("Test timed out")

        return "success"

    registry.register("slow_task", slow_task)

    job = Job(
        name="slow_task",
        payload={}
    )

    storage.enqueue(job)

    worker = Worker(
        storage,
        registry,
        lease_seconds=2
    )

    with ThreadPoolExecutor(max_workers=1) as executor:

        future = executor.submit(worker.run_once)

        try:

            assert started.wait(timeout=3)

            time.sleep(2.5)

            assert storage.recover_expired_jobs() == 0

            assert storage.reserve_job() is None

        finally:

            finished.set()

        assert future.result(timeout=5) is True

    completed = storage.get_job(job.id)

    assert completed.status == JobStatus.COMPLETED

    assert completed.result == "success"

    assert completed.attempts == 1


def test_stale_worker_cannot_renew_new_lease(tmp_path):

    storage = JobStorage(
        str(tmp_path / "test.db")
    )

    job = Job(name="task", payload={})

    storage.enqueue(job)

    with patch(
        "queueforge.storage.time.time",
        return_value=100
    ):
        first = storage.reserve_job(
            lease_seconds=10
        )

    with patch(
        "queueforge.storage.time.time",
        return_value=111
    ):

        storage.recover_expired_jobs()

        second = storage.reserve_job()

        assert first.reservation_token != second.reservation_token

        assert storage.renew_lease(
            first.id,
            first.reservation_token
        ) is False

        assert storage.renew_lease(
            second.id,
            second.reservation_token
        ) is True
