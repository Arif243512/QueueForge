
import logging
import time

from queueforge.models import Job
from queueforge.storage import JobStorage
from queueforge.registry import TaskRegistry
from queueforge.worker import Worker


def generate_report(report_name: str) -> None:
    print(f"Generating report: {report_name}")
    time.sleep(1)
    print(f"Report completed: {report_name}")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s"
    )

    storage = JobStorage("demo.db")
    registry = TaskRegistry()

    registry.register("generate_report", generate_report)

    for name in ["Sales", "Revenue", "Inventory"]:
        job = Job(
            name="generate_report",
            payload={"report_name": name}
        )

        storage.enqueue(job)

    worker = Worker(storage, registry)

    while worker.run_once():
        pass

    print("All available jobs processed.")


if __name__ == "__main__":
    main()
