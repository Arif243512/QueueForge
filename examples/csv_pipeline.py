
import time

from queueforge.models import Job
from queueforge.storage import JobStorage
from queueforge.csv_processor import DATA_DIR
from queueforge.tasks import create_registry
from queueforge.worker import Worker


def main() -> None:
    storage = JobStorage("csv_pipeline.db")
    registry = create_registry()

    worker = Worker(storage, registry)

    job_ids = []

    files = sorted(DATA_DIR.glob("*.csv"))

    if not files:
        print("No CSV files found.")
        return

    start = time.perf_counter()

    for file in files:
        job = Job(
            name="analyze_csv",
            payload={
                "filename": file.name
            }
        )

        job_id = storage.enqueue(job)
        job_ids.append(job_id)

        print(f"Queued: {file.name}")

    while worker.run_once():
        pass

    elapsed = time.perf_counter() - start

    print("\n--- PIPELINE RESULTS ---")

    for job_id in job_ids:
        job = storage.get_job(job_id)

        if job is None:
            continue

        print(f"\nJob: {job.id}")
        print(f"Status: {job.status.value}")

        if job.result is not None:
            print(f"File: {job.result['filename']}")
            print(f"Rows: {job.result['row_count']}")
            print(
                f"Missing values: "
                f"{job.result['total_missing_values']}"
            )

        if job.last_error:
            print(f"Error: {job.last_error}")

    print(f"\nElapsed time: {elapsed:.4f} seconds")


if __name__ == "__main__":
    main()
