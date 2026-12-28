
from queueforge.models import Job, JobStatus
from queueforge.storage import JobStorage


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
