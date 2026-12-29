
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
            conn.execute("BEGIN IMMEDIATE")
            self._migrate_database(conn)
    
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
            last_error=row["last_error"],
            idempotency_key=row["idempotency_key"],
            result=(
                json.loads(row["result"])
                if row["result"] is not None
                else None
            ),
            completed_at=row["completed_at"]
        )


    
    def enqueue(self, job: Job) -> str:
        """Persist a job while preventing duplicate submissions."""

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")

            if job.idempotency_key is not None:
                existing = conn.execute("""
                    SELECT id, name, payload, max_attempts
                    FROM jobs
                    WHERE idempotency_key = ?
                """, (job.idempotency_key,)).fetchone()

                if existing is not None:
                    if (
                        existing["name"] != job.name
                        or json.loads(existing["payload"]) != job.payload
                        or existing["max_attempts"] != job.max_attempts
                    ):
                        raise ValueError(
                            "Idempotency key already used "
                            "for a different job"
                        )

                    return existing["id"]

            conn.execute("""
                INSERT INTO jobs (
                    id, name, payload, status,
                    attempts, max_attempts,
                    created_at, available_at,
                    lease_until, reservation_token,
                    last_error, idempotency_key,
                    result, completed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                job.last_error,
                job.idempotency_key,
                json.dumps(job.result),
                job.completed_at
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
        token: str,
        result: object = None
    ) -> bool:

        serialized_result = json.dumps(
            result,
            allow_nan=False
        )

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")

            now = time.time()

            cursor = conn.execute("""
                UPDATE jobs
                SET status = ?,
                    result = ?,
                    completed_at = ?,
                    lease_until = NULL,
                    reservation_token = NULL
                WHERE id = ?
                  AND status = ?
                  AND reservation_token = ?
                  AND lease_until > ?
            """, (
                JobStatus.COMPLETED.value,
                serialized_result,
                now,
                job_id,
                JobStatus.RUNNING.value,
                token,
                now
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
    
    @staticmethod
    def _migrate_database(conn: sqlite3.Connection) -> None:
        """Add new columns without deleting existing jobs."""

        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(jobs)")
        }

        migrations = {
            "idempotency_key": "TEXT",
            "result": "TEXT",
            "completed_at": "REAL"
        }

        for name, data_type in migrations.items():
            if name not in columns:
                conn.execute(
                    f"ALTER TABLE jobs ADD COLUMN {name} {data_type}"
                )

        conn.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_jobs_idempotency
            ON jobs(idempotency_key)
            WHERE idempotency_key IS NOT NULL
        """)
    
    def cancel_job(self, job_id: str) -> bool:
        """Cancel a job that has not started running."""

        with self._connect() as conn:
            cursor = conn.execute("""
                UPDATE jobs
                SET status = ?
                WHERE id = ?
                  AND status = ?
            """, (
                JobStatus.CANCELLED.value,
                job_id,
                JobStatus.PENDING.value
            ))

            return cursor.rowcount == 1
    
    def list_jobs(
        self,
        status: JobStatus | None = None,
        limit: int = 100,
        offset: int = 0
    ) -> list[Job]:
        """Return jobs with optional status filtering."""

        if not 1 <= limit <= 1000:
            raise ValueError("Invalid limit")

        if offset < 0:
            raise ValueError("Invalid offset")

        with self._connect() as conn:
            if status is None:
                rows = conn.execute("""
                    SELECT * FROM jobs
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ? OFFSET ?
                """, (limit, offset)).fetchall()

            else:
                rows = conn.execute("""
                    SELECT * FROM jobs
                    WHERE status = ?
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ? OFFSET ?
                """, (
                    status.value,
                    limit,
                    offset
                )).fetchall()

        return [self._row_to_job(row) for row in rows]

    def get_metrics(self) -> dict[str, int]:
        """Return job counts grouped by status."""

        metrics = {
            status.value: 0
            for status in JobStatus
        }

        with self._connect() as conn:
            rows = conn.execute("""
                SELECT status, COUNT(*) AS count
                FROM jobs
                GROUP BY status
            """).fetchall()

        for row in rows:
            metrics[row["status"]] = row["count"]

        metrics["total"] = sum(metrics.values())

        return metrics
    
    def renew_lease(
        self,
        job_id: str,
        token: str,
        lease_seconds: float = 60.0
    ) -> bool:
        """Extend the lease of an actively reserved job."""

        if lease_seconds <= 0:
            raise ValueError("Lease duration must be positive")

        with self._connect() as conn:

            conn.execute("BEGIN IMMEDIATE")

            now = time.time()

            cursor = conn.execute("""
                UPDATE jobs
                SET lease_until = ?
                WHERE id = ?
                  AND status = ?
                  AND reservation_token = ?
                  AND lease_until > ?
            """, (
                now + lease_seconds,
                job_id,
                JobStatus.RUNNING.value,
                token,
                now
            ))

            return cursor.rowcount == 1
