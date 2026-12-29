
import argparse
import logging
import os

from queueforge.storage import JobStorage
from queueforge.tasks import create_registry
from queueforge.worker import Worker


def main() -> None:
    parser = argparse.ArgumentParser(
        description="QueueForge background worker"
    )

    parser.add_argument(
        "--db",
        default=os.getenv(
            "QUEUEFORGE_DB",
            "queueforge.db"
        ),
        help="SQLite database path"
    )

    parser.add_argument(
        "--poll-interval",
        type=float,
        default=0.5
    )

    parser.add_argument(
        "--lease-seconds",
        type=float,
        default=60.0
    )

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format=(
            "%(asctime)s | %(levelname)s | %(message)s"
        )
    )

    storage = JobStorage(args.db)
    registry = create_registry()

    worker = Worker(
        storage=storage,
        registry=registry,
        poll_interval=args.poll_interval,
        lease_seconds=args.lease_seconds
    )

    try:
        worker.run_forever()

    except KeyboardInterrupt:
        worker.stop()
        logging.info("Worker shutdown requested")


if __name__ == "__main__":
    main()
