
import pytest

from queueforge.models import Job, JobStatus
from queueforge.storage import JobStorage
from queueforge.registry import TaskRegistry
from queueforge.worker import Worker
from queueforge.retry import RetryPolicy

def test_task_registration():
    registry = TaskRegistry()

    def add(a, b):
        return a + b

    registry.register("add", add)

    assert registry.contains("add")
    assert registry.get("add")(2, 3) == 5
    assert registry.list_tasks() == ["add"]


def test_duplicate_registration():
    registry = TaskRegistry()
    registry.register("example", lambda: None)

    with pytest.raises(ValueError):
        registry.register("example", lambda: None)


def test_unknown_task():
    registry = TaskRegistry()

    with pytest.raises(KeyError):
        registry.get("unknown")


def test_worker_executes_job(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))
    registry = TaskRegistry()

    results = []

    def add(a, b):
        results.append(a + b)

    registry.register("add", add)

    job = Job(name="add", payload={"a": 5, "b": 3})
    storage.enqueue(job)

    worker = Worker(
    storage,
    registry,
    retry_policy=RetryPolicy(base_delay=0)
    )

    assert worker.run_once() is True
    assert results == [8]
    assert storage.get_job(job.id).status == JobStatus.COMPLETED


def test_worker_empty_queue(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))
    worker = Worker(storage, TaskRegistry())

    assert worker.run_once() is False


def test_worker_retries_failed_job(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))
    registry = TaskRegistry()

    def failing_task():
        raise RuntimeError("Temporary failure")

    registry.register("fail", failing_task)

    job = Job(name="fail", payload={}, max_attempts=3)
    storage.enqueue(job)

    worker = Worker(
    storage,
    registry,
    retry_policy=RetryPolicy(base_delay=0)
    )
    worker.run_once()

    updated = storage.get_job(job.id)

    assert updated.status == JobStatus.PENDING
    assert updated.attempts == 1


def test_worker_exhausts_retries(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))
    registry = TaskRegistry()

    def failing_task():
        raise RuntimeError("Permanent failure")

    registry.register("fail", failing_task)

    job = Job(name="fail", payload={}, max_attempts=3)
    storage.enqueue(job)

    worker = Worker(
    storage,
    registry,
    retry_policy=RetryPolicy(base_delay=0)
    )

    for _ in range(3):
        worker.run_once()

    updated = storage.get_job(job.id)

    assert updated.status == JobStatus.FAILED
    assert updated.attempts == 3
    assert worker.run_once() is False


def test_worker_recovers_from_temporary_failure(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))
    registry = TaskRegistry()

    attempts = []

    def unstable_task():
        attempts.append(1)

        if len(attempts) == 1:
            raise RuntimeError("Temporary failure")

    registry.register("unstable", unstable_task)

    job = Job(name="unstable", payload={})
    storage.enqueue(job)

    worker = Worker(
    storage,
    registry,
    retry_policy=RetryPolicy(base_delay=0)
    )

    worker.run_once()
    assert storage.get_job(job.id).status == JobStatus.PENDING

    worker.run_once()
    assert storage.get_job(job.id).status == JobStatus.COMPLETED
    assert storage.get_job(job.id).attempts == 2
