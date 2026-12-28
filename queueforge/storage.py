
import json
import sqlite3
import time

from contextlib import contextmanager
from uuid import uuid4

from queueforge.models import Job, JobStatus


class JobStorage:
    """Persistent, transactional SQLite job storage."""

    def __init__(self, db_path: str = "queueforge.db") -> None:
        self.db_path = db_path
        self._initialize_database()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row

        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _initialize_database(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL,
                    max_attempts INTEGER NOT NULL,
                    created_at REAL NOT NULL,
                    available_at REAL NOT NULL,
                    lease_until REAL,
                    reservation_token TEXT,
                    last_error TEXT
                )
            """)

            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_jobs_available
                ON jobs(status, available_at, created_at)
            """)

            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_jobs_lease
                ON jobs(status, lease_until)
            """)

    @staticmethod
    def _row_to_job(row: sqlite3.Row) -> Job:
        return Job(
            id=row["id"],
            name=row["name"],
            payload=json.loads(row["payload"]),
            status=JobStatus(row["status"]),
            attempts=row["attempts"],
            max_attempts=row["max_attempts"],
            created_at=row["created_at"],
            available_at=row["available_at"],
            lease_until=row["lease_until"],
            reservation_token=row["reservation_token"],
            last_error=row["last_error"]
        )

    def enqueue(self, job: Job) -> str:
        with self._connect() as conn:
            conn.execute("""
                INSERT INTO jobs (
                    id, name, payload, status,
                    attempts, max_attempts,
                    created_at, available_at,
                    lease_until, reservation_token,
                    last_error
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                job.id,
                job.name,
                json.dumps(job.payload),
                job.status.value,
                job.attempts,
                job.max_attempts,
                job.created_at,
                job.available_at,
                job.lease_until,
                job.reservation_token,
                job.last_error
            ))

        return job.id

    def get_job(self, job_id: str) -> Job | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM jobs WHERE id = ?",
                (job_id,)
            ).fetchone()

        return None if row is None else self._row_to_job(row)

    def reserve_job(
        self,
        lease_seconds: float = 60.0
    ) -> Job | None:

        if lease_seconds <= 0:
            raise ValueError("Lease must be positive")

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")

            now = time.time()

            row = conn.execute("""
                SELECT * FROM jobs
                WHERE status = ?
                  AND available_at <= ?
                  AND attempts < max_attempts
                ORDER BY created_at ASC, rowid ASC
                LIMIT 1
            """, (
                JobStatus.PENDING.value,
                now
            )).fetchone()

            if row is None:
                return None

            token = str(uuid4())

            conn.execute("""
                UPDATE jobs
                SET status = ?,
                    attempts = attempts + 1,
                    lease_until = ?,
                    reservation_token = ?
                WHERE id = ?
            """, (
                JobStatus.RUNNING.value,
                now + lease_seconds,
                token,
                row["id"]
            ))

            updated = conn.execute(
                "SELECT * FROM jobs WHERE id = ?",
                (row["id"],)
            ).fetchone()

            return self._row_to_job(updated)

    def complete_job(
        self,
        job_id: str,
        token: str
    ) -> bool:

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")

            cursor = conn.execute("""
                UPDATE jobs
                SET status = ?,
                    lease_until = NULL,
                    reservation_token = NULL
                WHERE id = ?
                  AND status = ?
                  AND reservation_token = ?
                  AND lease_until > ?
            """, (
                JobStatus.COMPLETED.value,
                job_id,
                JobStatus.RUNNING.value,
                token,
                time.time()
            ))

            return cursor.rowcount == 1

    def fail_job(
        self,
        job_id: str,
        token: str,
        error: str,
        retry_delay: float = 0.0
    ) -> bool:

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")

            now = time.time()

            cursor = conn.execute("""
                UPDATE jobs
                SET status = CASE
                    WHEN attempts >= max_attempts THEN ?
                    ELSE ?
                END,
                available_at = ?,
                last_error = ?,
                lease_until = NULL,
                reservation_token = NULL
                WHERE id = ?
                  AND status = ?
                  AND reservation_token = ?
                  AND lease_until > ?
            """, (
                JobStatus.FAILED.value,
                JobStatus.PENDING.value,
                now + max(0, retry_delay),
                error,
                job_id,
                JobStatus.RUNNING.value,
                token,
                now
            ))

            return cursor.rowcount == 1

    def recover_expired_jobs(self) -> int:
        """Recover jobs whose worker lease has expired."""

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")

            now = time.time()

            cursor = conn.execute("""
                UPDATE jobs
                SET status = CASE
                    WHEN attempts >= max_attempts THEN ?
                    ELSE ?
                END,
                available_at = ?,
                lease_until = NULL,
                reservation_token = NULL,
                last_error = 'Worker lease expired'
                WHERE status = ?
                  AND lease_until <= ?
            """, (
                JobStatus.FAILED.value,
                JobStatus.PENDING.value,
                now,
                JobStatus.RUNNING.value,
                now
            ))

            return cursor.rowcount
