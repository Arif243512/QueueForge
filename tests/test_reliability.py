
from unittest.mock import patch

from queueforge.models import Job, JobStatus
from queueforge.storage import JobStorage
from queueforge.retry import RetryPolicy


def test_exponential_backoff():
    policy = RetryPolicy(base_delay=2, max_delay=60)

    assert policy.delay(1) == 2
    assert policy.delay(2) == 4
    assert policy.delay(3) == 8
    assert policy.delay(4) == 16
    assert policy.delay(10) == 60


def test_scheduled_retry(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    job = Job(name="example", payload={})
    storage.enqueue(job)

    with patch("queueforge.storage.time.time", return_value=100):
        reserved = storage.reserve_job()

        storage.fail_job(
            job.id,
            reserved.reservation_token,
            "Temporary error",
            retry_delay=10
        )

    with patch("queueforge.storage.time.time", return_value=105):
        assert storage.reserve_job() is None

    with patch("queueforge.storage.time.time", return_value=110):
        retried = storage.reserve_job()

        assert retried is not None
        assert retried.attempts == 2


def test_crash_recovery(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    job = Job(name="example", payload={})
    storage.enqueue(job)

    with patch("queueforge.storage.time.time", return_value=100):
        storage.reserve_job(lease_seconds=10)

    with patch("queueforge.storage.time.time", return_value=105):
        assert storage.recover_expired_jobs() == 0

    with patch("queueforge.storage.time.time", return_value=111):
        assert storage.recover_expired_jobs() == 1

        recovered = storage.get_job(job.id)

        assert recovered.status == JobStatus.PENDING
        assert recovered.reservation_token is None


def test_stale_worker_rejected(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    job = Job(name="example", payload={})
    storage.enqueue(job)

    with patch("queueforge.storage.time.time", return_value=100):
        first = storage.reserve_job(lease_seconds=10)

    with patch("queueforge.storage.time.time", return_value=111):
        storage.recover_expired_jobs()

        second = storage.reserve_job()

        assert first.reservation_token != second.reservation_token

        assert storage.complete_job(
            job.id,
            first.reservation_token
        ) is False

        assert storage.complete_job(
            job.id,
            second.reservation_token
        ) is True


def test_expired_worker_cannot_complete(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    job = Job(name="example", payload={})
    storage.enqueue(job)

    with patch("queueforge.storage.time.time", return_value=100):
        reserved = storage.reserve_job(lease_seconds=10)

    with patch("queueforge.storage.time.time", return_value=111):
        assert storage.complete_job(
            job.id,
            reserved.reservation_token
        ) is False


def test_crash_exhausts_attempts(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    job = Job(
        name="example",
        payload={},
        max_attempts=1
    )

    storage.enqueue(job)

    with patch("queueforge.storage.time.time", return_value=100):
        storage.reserve_job(lease_seconds=10)

    with patch("queueforge.storage.time.time", return_value=111):
        storage.recover_expired_jobs()

        assert storage.get_job(job.id).status == JobStatus.FAILED
        assert storage.reserve_job() is None


def test_error_persistence(tmp_path):
    storage = JobStorage(str(tmp_path / "test.db"))

    job = Job(name="example", payload={})
    storage.enqueue(job)

    reserved = storage.reserve_job()

    storage.fail_job(
        job.id,
        reserved.reservation_token,
        "Connection refused"
    )

    assert storage.get_job(job.id).last_error == "Connection refused"
