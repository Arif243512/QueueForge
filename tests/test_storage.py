
from queueforge.models import Job, JobStatus
from queueforge.storage import JobStorage
from concurrent.futures import ThreadPoolExecutor
from queueforge.retry import RetryPolicy

def test_enqueue_and_retrieve(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    job = Job(
        name="process_csv",
        payload={"filename": "sales.csv"}
    )

    job_id = storage.enqueue(job)
    retrieved = storage.get_job(job_id)

    assert retrieved is not None
    assert retrieved.id == job.id
    assert retrieved.payload == job.payload
    assert retrieved.status == JobStatus.PENDING


def test_nonexistent_job(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    assert storage.get_job("unknown-id") is None


def test_persistence(tmp_path):
    db_path = str(tmp_path / "test.db")

    storage1 = JobStorage(db_path)
    job = Job(name="example", payload={})
    storage1.enqueue(job)

    storage2 = JobStorage(db_path)

    assert storage2.get_job(job.id) == job


def test_unique_job_ids():
    job1 = Job(name="example", payload={})
    job2 = Job(name="example", payload={})

    assert job1.id != job2.id

def test_reserve_job(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))
    job = Job(name="example", payload={})
    storage.enqueue(job)

    reserved = storage.reserve_job()

    assert reserved is not None
    assert reserved.id == job.id
    assert reserved.status == JobStatus.RUNNING
    assert reserved.attempts == 1
    assert storage.get_job(job.id) == reserved


def test_reserve_empty_queue(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    assert storage.reserve_job() is None


def test_fifo_order(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    first = Job(name="first", payload={})
    second = Job(name="second", payload={})

    storage.enqueue(first)
    storage.enqueue(second)

    assert storage.reserve_job().id == first.id
    assert storage.reserve_job().id == second.id


def test_complete_job(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    job = Job(name="example", payload={})
    storage.enqueue(job)

    reserved = storage.reserve_job()

    assert storage.complete_job(
        job.id,
        reserved.reservation_token
    ) is True

    assert storage.get_job(job.id).status == JobStatus.COMPLETED

    assert storage.complete_job(
        job.id,
        reserved.reservation_token
    ) is False


def test_concurrent_reservation(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))
    job = Job(name="example", payload={})
    storage.enqueue(job)

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = [
            executor.submit(storage.reserve_job)
            for _ in range(10)
        ]

        results = [future.result() for future in futures]

    reserved_jobs = [
        result for result in results
        if result is not None
    ]

    assert len(reserved_jobs) == 1
    assert reserved_jobs[0].id == job.id
