
import pytest

from fastapi.testclient import TestClient

from queueforge.api import create_app
from queueforge.storage import JobStorage
from queueforge.tasks import create_registry
from queueforge.worker import Worker


@pytest.fixture
def client(tmp_path):
    app = create_app(str(tmp_path / "test.db"))

    with TestClient(app) as test_client:
        yield test_client


def test_health(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_list_tasks(client):
    response = client.get("/tasks")

    assert response.status_code == 200
    assert "add" in response.json()["tasks"]


def test_submit_job(client):
    response = client.post("/jobs", json={
        "name": "add",
        "payload": {"a": 5, "b": 3}
    })

    assert response.status_code == 202
    assert response.json()["status"] == "pending"


def test_unknown_task(client):
    response = client.post("/jobs", json={
        "name": "unknown",
        "payload": {}
    })

    assert response.status_code == 400


def test_invalid_request(client):
    response = client.post("/jobs", json={
        "name": "add",
        "max_attempts": -1
    })

    assert response.status_code == 422


def test_get_job(client):
    created = client.post("/jobs", json={
        "name": "add",
        "payload": {"a": 1, "b": 2}
    }).json()

    response = client.get(
        f"/jobs/{created['id']}"
    )

    assert response.status_code == 200
    assert response.json()["id"] == created["id"]


def test_job_not_found(client):
    response = client.get("/jobs/unknown")

    assert response.status_code == 404


def test_cancel_job(client):
    created = client.post("/jobs", json={
        "name": "add",
        "payload": {"a": 1, "b": 2}
    }).json()

    response = client.post(
        f"/jobs/{created['id']}/cancel"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"


def test_idempotent_submission(client):
    request = {
        "name": "add",
        "payload": {"a": 5, "b": 3},
        "idempotency_key": "same-request"
    }

    first = client.post("/jobs", json=request)
    second = client.post("/jobs", json=request)

    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json()["id"] == second.json()["id"]


def test_idempotency_conflict(client):
    client.post("/jobs", json={
        "name": "add",
        "payload": {"a": 1, "b": 2},
        "idempotency_key": "same-key"
    })

    response = client.post("/jobs", json={
        "name": "add",
        "payload": {"a": 5, "b": 6},
        "idempotency_key": "same-key"
    })

    assert response.status_code == 409


def test_pagination(client):
    for i in range(5):
        client.post("/jobs", json={
            "name": "add",
            "payload": {"a": i, "b": 1}
        })

    first = client.get(
        "/jobs?limit=2&offset=0"
    ).json()

    second = client.get(
        "/jobs?limit=2&offset=2"
    ).json()

    assert len(first) == 2
    assert len(second) == 2

    first_ids = {job["id"] for job in first}
    second_ids = {job["id"] for job in second}

    assert first_ids.isdisjoint(second_ids)


def test_metrics(client):
    client.post("/jobs", json={
        "name": "add",
        "payload": {"a": 1, "b": 2}
    })

    response = client.get("/metrics")

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["pending"] == 1


def test_end_to_end_execution(tmp_path):
    db_path = str(tmp_path / "integration.db")
    app = create_app(db_path)

    with TestClient(app) as client:
        response = client.post("/jobs", json={
            "name": "add",
            "payload": {"a": 15, "b": 27}
        })

        assert response.status_code == 202

        job_id = response.json()["id"]

        worker = Worker(
            JobStorage(db_path),
            create_registry()
        )

        assert worker.run_once() is True

        completed = client.get(
            f"/jobs/{job_id}"
        ).json()

        assert completed["status"] == "completed"
        assert completed["result"] == 42
        assert completed["attempts"] == 1
