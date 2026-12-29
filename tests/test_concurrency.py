
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

from queueforge.models import Job, JobStatus
from queueforge.storage import JobStorage
from queueforge.registry import TaskRegistry
from queueforge.worker import Worker


def test_multiple_workers_no_duplicate_execution(tmp_path):

    storage = JobStorage(
        str(tmp_path / "concurrency.db")
    )

    registry = TaskRegistry()

    executions = []

    lock = Lock()

    def record_task(value: int) -> int:

        with lock:
            executions.append(value)

        return value

    registry.register("record_task", record_task)

    job_ids = []

    for value in range(50):

        job = Job(
            name="record_task",
            payload={"value": value}
        )

        storage.enqueue(job)

        job_ids.append(job.id)

    def process_jobs():

        worker = Worker(storage, registry)

        while worker.run_once():
            pass

    with ThreadPoolExecutor(max_workers=4) as executor:

        futures = [
            executor.submit(process_jobs)
            for _ in range(4)
        ]

        for future in futures:
            future.result()

    counts = Counter(executions)

    assert len(executions) == 50

    assert len(counts) == 50

    assert all(
        count == 1
        for count in counts.values()
    )

    assert set(executions) == set(range(50))

    for job_id in job_ids:

        job = storage.get_job(job_id)

        assert job.status == JobStatus.COMPLETED

        assert job.attempts == 1


def test_concurrent_workers_empty_queue(tmp_path):

    storage = JobStorage(
        str(tmp_path / "empty.db")
    )

    registry = TaskRegistry()

    def process():

        worker = Worker(storage, registry)

        return worker.run_once()

    with ThreadPoolExecutor(max_workers=8) as executor:

        futures = [
            executor.submit(process)
            for _ in range(8)
        ]

        results = [
            future.result()
            for future in futures
        ]

    assert results == [False] * 8


def test_concurrent_workers_preserve_results(tmp_path):

    storage = JobStorage(
        str(tmp_path / "results.db")
    )

    registry = TaskRegistry()

    registry.register(
        "square",
        lambda value: value ** 2
    )

    expected_results = {}

    for value in range(30):

        job = Job(
            name="square",
            payload={"value": value}
        )

        storage.enqueue(job)

        expected_results[job.id] = value ** 2

    def process():

        worker = Worker(storage, registry)

        while worker.run_once():
            pass

    with ThreadPoolExecutor(max_workers=4) as executor:

        futures = [
            executor.submit(process)
            for _ in range(4)
        ]

        for future in futures:
            future.result()

    for job_id, expected in expected_results.items():

        job = storage.get_job(job_id)

        assert job.status == JobStatus.COMPLETED

        assert job.result == expected
