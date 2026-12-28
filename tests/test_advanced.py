
import pytest

from concurrent.futures import ThreadPoolExecutor

from queueforge.models import Job, JobStatus
from queueforge.storage import JobStorage
from queueforge.registry import TaskRegistry
from queueforge.worker import Worker


def test_idempotent_enqueue(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    first = Job(
        name="report",
        payload={"year": 2026},
        idempotency_key="report-2026"
    )

    second = Job(
        name="report",
        payload={"year": 2026},
        idempotency_key="report-2026"
    )

    assert storage.enqueue(first) == storage.enqueue(second)

    assert storage.get_job(second.id) is None


def test_idempotency_conflict(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    storage.enqueue(Job(
        name="report",
        payload={"year": 2026},
        idempotency_key="same-key"
    ))

    with pytest.raises(ValueError):
        storage.enqueue(Job(
            name="report",
            payload={"year": 2027},
            idempotency_key="same-key"
        ))


def test_concurrent_idempotency(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    def submit():
        return storage.enqueue(Job(
            name="report",
            payload={},
            idempotency_key="shared-key"
        ))

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = [
            executor.submit(submit)
            for _ in range(10)
        ]

        ids = [future.result() for future in futures]

    assert len(set(ids)) == 1

    assert storage.reserve_job() is not None
    assert storage.reserve_job() is None


def test_result_persistence(tmp_path):
    db_path = str(tmp_path / "test.db")
    storage = JobStorage(db_path)

    registry = TaskRegistry()
    registry.register("add", lambda a, b: a + b)

    job = Job(
        name="add",
        payload={"a": 5, "b": 3}
    )

    storage.enqueue(job)

    worker = Worker(storage, registry)
    worker.run_once()

    reopened = JobStorage(db_path)
    completed = reopened.get_job(job.id)

    assert completed.result == 8
    assert completed.status == JobStatus.COMPLETED
    assert completed.completed_at is not None


def test_cancel_pending_job(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    job = Job(name="example", payload={})
    storage.enqueue(job)

    assert storage.cancel_job(job.id) is True
    assert storage.get_job(job.id).status == JobStatus.CANCELLED
    assert storage.reserve_job() is None


def test_cannot_cancel_running_job(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    job = Job(name="example", payload={})
    storage.enqueue(job)
    storage.reserve_job()

    assert storage.cancel_job(job.id) is False
    assert storage.get_job(job.id).status == JobStatus.RUNNING


def test_cancel_unknown_job(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    assert storage.cancel_job("unknown") is False


def test_nonserializable_result(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    registry = TaskRegistry()
    registry.register("invalid", lambda: object())

    job = Job(
        name="invalid",
        payload={},
        max_attempts=1
    )

    storage.enqueue(job)

    worker = Worker(storage, registry)
    worker.run_once()

    updated = storage.get_job(job.id)

    assert updated.status == JobStatus.FAILED
    assert updated.last_error is not None
