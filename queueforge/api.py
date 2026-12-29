from pathlib import Path

from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import os
import time

from fastapi import FastAPI, HTTPException, Query

from queueforge.models import Job, JobStatus
from queueforge.storage import JobStorage
from queueforge.schemas import JobCreate, JobResponse
from queueforge.tasks import create_registry


def create_app(
    db_path: str = "queueforge.db"
) -> FastAPI:
    """Create a QueueForge API instance."""

    app = FastAPI(
        title="QueueForge",
        description=(
            "A persistent background job processing engine"
        ),
        version="0.1.0"
    )

    storage = JobStorage(db_path)
    registry = create_registry()

    @app.get("/")
    def root():
        return {
            "service": "QueueForge",
            "version": "0.1.0",
            "documentation": "/docs"
        }

    @app.get("/health")
    def health():
        storage.get_metrics()

        return {
            "status": "healthy",
            "database": "connected"
        }

    @app.get("/tasks")
    def list_tasks():
        return {
            "tasks": registry.list_tasks()
        }

    @app.post(
        "/jobs",
        response_model=JobResponse,
        status_code=202
    )
    def submit_job(request: JobCreate):
        if not registry.contains(request.name):
            raise HTTPException(
                status_code=400,
                detail="Unknown task name"
            )

        job = Job(
            name=request.name,
            payload=request.payload,
            max_attempts=request.max_attempts,
            idempotency_key=request.idempotency_key,
            available_at=time.time() + request.delay_seconds
        )

        try:
            job_id = storage.enqueue(job)

        except ValueError as exc:
            raise HTTPException(
                status_code=409,
                detail=str(exc)
            ) from exc

        return storage.get_job(job_id)

    @app.get(
        "/jobs",
        response_model=list[JobResponse]
    )
    def list_jobs(
        status: JobStatus | None = None,
        limit: int = Query(default=100, ge=1, le=1000),
        offset: int = Query(default=0, ge=0)
    ):
        return storage.list_jobs(
            status=status,
            limit=limit,
            offset=offset
        )

    @app.get(
        "/jobs/{job_id}",
        response_model=JobResponse
    )
    def get_job(job_id: str):
        job = storage.get_job(job_id)

        if job is None:
            raise HTTPException(
                status_code=404,
                detail="Job not found"
            )

        return job

    @app.post(
        "/jobs/{job_id}/cancel",
        response_model=JobResponse
    )
    def cancel_job(job_id: str):
        if storage.get_job(job_id) is None:
            raise HTTPException(
                status_code=404,
                detail="Job not found"
            )

        if not storage.cancel_job(job_id):
            raise HTTPException(
                status_code=409,
                detail="Only pending jobs can be cancelled"
            )

        return storage.get_job(job_id)

    @app.get("/metrics")
    def metrics():
        return storage.get_metrics()

    static_dir = Path(__file__).resolve().parent / "static"

    app.mount(
        "/static",
        StaticFiles(directory=str(static_dir)),
        name="static"
    )

    @app.get("/dashboard", include_in_schema=False)
    def dashboard():
        return FileResponse(
            static_dir / "index.html"
        )

    return app


app = create_app(
    os.getenv("QUEUEFORGE_DB", "queueforge.db")
)
