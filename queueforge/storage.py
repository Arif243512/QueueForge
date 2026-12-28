
import sqlite3
import json

from queueforge.models import Job, JobStatus


class JobStorage:
    """Persistent SQLite storage for background jobs."""

    def __init__(self, db_path: str = "queueforge.db") -> None:
        self.db_path = db_path
        self._initialize_database()

    def _initialize_database(self) -> None:
        """Create the jobs table if it does not exist."""

        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL,
                    max_attempts INTEGER NOT NULL
                )
            """)

    def enqueue(self, job: Job) -> str:
        """Store a new job and return its unique ID."""

        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO jobs (
                    id, name, payload, status,
                    attempts, max_attempts
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                job.id,
                job.name,
                json.dumps(job.payload),
                job.status.value,
                job.attempts,
                job.max_attempts
            ))

        return job.id

    def get_job(self, job_id: str) -> Job | None:
        """Retrieve a job by its unique ID."""

        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT * FROM jobs WHERE id = ?",
                (job_id,)
            ).fetchone()

        if row is None:
            return None

        return Job(
            id=row[0],
            name=row[1],
            payload=json.loads(row[2]),
            status=JobStatus(row[3]),
            attempts=row[4],
            max_attempts=row[5]
        )
    
    def reserve_job(self) -> Job | None:
        """Atomically reserve the oldest available job."""

        with sqlite3.connect(self.db_path, timeout=10) as conn:
            conn.execute("BEGIN IMMEDIATE")

            row = conn.execute("""
                SELECT id, name, payload, status,
                       attempts, max_attempts
                FROM jobs
                WHERE status = ?
                  AND attempts < max_attempts
                ORDER BY rowid ASC
                LIMIT 1
            """, (JobStatus.PENDING.value,)).fetchone()

            if row is None:
                return None

            conn.execute("""
                UPDATE jobs
                SET status = ?, attempts = attempts + 1
                WHERE id = ?
            """, (
                JobStatus.RUNNING.value,
                row[0]
            ))

            return Job(
                id=row[0],
                name=row[1],
                payload=json.loads(row[2]),
                status=JobStatus.RUNNING,
                attempts=row[4] + 1,
                max_attempts=row[5]
            )
    
    def complete_job(self, job_id: str) -> bool:
        """Mark a running job as completed."""

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                UPDATE jobs
                SET status = ?
                WHERE id = ? AND status = ?
            """, (
                JobStatus.COMPLETED.value,
                job_id,
                JobStatus.RUNNING.value
            ))

            return cursor.rowcount == 1
    
    def fail_job(self, job_id: str) -> bool:
        """Retry a failed job or mark it permanently failed."""

        with sqlite3.connect(self.db_path, timeout=10) as conn:
            cursor = conn.execute("""
                UPDATE jobs
                SET status = CASE
                    WHEN attempts >= max_attempts THEN ?
                    ELSE ?
                END
                WHERE id = ? AND status = ?
            """, (
                JobStatus.FAILED.value,
                JobStatus.PENDING.value,
                job_id,
                JobStatus.RUNNING.value
            ))

            return cursor.rowcount == 1
