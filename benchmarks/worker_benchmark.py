
import argparse
import csv
import math
import time

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from queueforge.models import Job, JobStatus
from queueforge.storage import JobStorage
from queueforge.registry import TaskRegistry
from queueforge.worker import Worker


def benchmark_task(duration: float) -> dict:
    """Simulate an I/O-bound background task."""

    time.sleep(duration)

    return {"processed": True}


def percentile(values: list[float], p: float) -> float:
    """Calculate a percentile using the nearest-rank method."""

    if not values:
        raise ValueError("Values cannot be empty")

    if not 0 < p <= 100:
        raise ValueError("Invalid percentile")

    ordered = sorted(values)

    index = math.ceil(p / 100 * len(ordered)) - 1

    return ordered[index]


def drain_queue(worker: Worker) -> int:
    """Process available jobs until the queue is empty."""

    processed = 0

    while worker.run_once():
        processed += 1

    return processed


def run_benchmark(
    worker_count: int,
    job_count: int = 100,
    task_duration: float = 0.05
) -> dict:

    with TemporaryDirectory() as directory:

        db_path = str(Path(directory) / "benchmark.db")

        storage = JobStorage(db_path)

        registry = TaskRegistry()

        registry.register(
            "benchmark_task",
            benchmark_task
        )

        job_ids = []

        for _ in range(job_count):

            job = Job(
                name="benchmark_task",
                payload={"duration": task_duration},
                max_attempts=1
            )

            storage.enqueue(job)

            job_ids.append(job.id)

        workers = [
            Worker(
                storage=storage,
                registry=registry,
                lease_seconds=60
            )
            for _ in range(worker_count)
        ]

        start = time.perf_counter()

        with ThreadPoolExecutor(
            max_workers=worker_count
        ) as executor:

            processed_counts = list(
                executor.map(drain_queue, workers)
            )

        elapsed = time.perf_counter() - start

        jobs = [
            storage.get_job(job_id)
            for job_id in job_ids
        ]

        completed = [
            job for job in jobs
            if job is not None
            and job.status == JobStatus.COMPLETED
        ]

        latencies = [
            job.completed_at - job.created_at
            for job in completed
            if job.completed_at is not None
        ]

        if len(completed) != job_count:
            raise RuntimeError(
                "Some benchmark jobs did not complete"
            )

        if any(job.attempts != 1 for job in completed):
            raise RuntimeError(
                "Unexpected repeated job attempt"
            )

        if sum(processed_counts) != job_count:
            raise RuntimeError(
                "Unexpected execution count"
            )

        return {
            "workers": worker_count,
            "jobs": job_count,
            "completed": len(completed),
            "elapsed_seconds": elapsed,
            "throughput": len(completed) / elapsed,
            "p50_latency_ms": median(latencies) * 1000,
            "p95_latency_ms": percentile(
                latencies, 95
            ) * 1000
        }


def main() -> None:

    parser = argparse.ArgumentParser(
        description="QueueForge performance benchmark"
    )

    parser.add_argument(
        "--jobs",
        type=int,
        default=100
    )

    parser.add_argument(
        "--duration",
        type=float,
        default=0.05
    )

    parser.add_argument(
        "--repeats",
        type=int,
        default=3
    )

    args = parser.parse_args()

    if args.jobs < 1 or args.repeats < 1:
        parser.error("Jobs and repeats must be positive")

    if not 0 <= args.duration <= 10:
        parser.error("Duration must be between 0 and 10")

    results = []

    baseline = None

    for worker_count in [1, 2, 4, 8]:

        print(f"\nBenchmarking {worker_count} workers...")

        trials = [
            run_benchmark(
                worker_count,
                args.jobs,
                args.duration
            )
            for _ in range(args.repeats)
        ]

        result = sorted(
            trials,
            key=lambda trial: trial["elapsed_seconds"]
        )[len(trials) // 2]

        elapsed = result["elapsed_seconds"]

        if baseline is None:
            baseline = elapsed

        speedup = baseline / elapsed

        efficiency = speedup / worker_count * 100

        result["speedup"] = speedup
        result["efficiency"] = efficiency

        results.append(result)

        print(f"Completed: {result['completed']}")
        print(f"Elapsed: {elapsed:.3f} seconds")
        print(f"Throughput: {result['throughput']:.2f} jobs/s")
        print(f"P95 latency: {result['p95_latency_ms']:.2f} ms")
        print(f"Speedup: {speedup:.2f}x")
        print(f"Efficiency: {efficiency:.2f}%")

    output_path = (
        Path(__file__).resolve().parent
        / "results.csv"
    )

    with output_path.open(
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=list(results[0].keys())
        )

        writer.writeheader()
        writer.writerows(results)

    print(f"\nResults saved to: {output_path}")


if __name__ == "__main__":
    main()
