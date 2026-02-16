"""
=============================================================================
GPU JOB MANAGER — Thread-safe job queue for GPU processing tasks
=============================================================================

Manages the lifecycle of GPU processing jobs (TTS and Avatar).
Each job runs in a background thread and its status is tracked in memory.

JOB STATES:
  queued     → Job accepted, waiting to start
  running    → Job is actively being processed on GPU
  done       → Job completed successfully
  error      → Job failed with an error

THREAD SAFETY:
  All job dict access is protected by a threading Lock to prevent
  race conditions between the main FastAPI thread (reading status)
  and worker threads (updating progress/status).

DATA STRUCTURE:
  Jobs are stored in a dict:
    self.jobs = {
        "job_id": {
            "status": "running",
            "progress": 0.5,
            "output_path": "/path/to/result.mp4",
            "error": None,
            "created_at": datetime,
        }
    }

NOTE: Jobs are stored in-memory only. If the server restarts,
  all job history is lost. For production, consider persisting to Redis.
=============================================================================
"""

import uuid
import threading
import datetime
from typing import Dict, Any, Callable, Optional
from loguru import logger


class JobManager:
    """
    Thread-safe manager for asynchronous GPU processing jobs.

    Provides job creation, background execution, status updates,
    and result retrieval.
    """

    def __init__(self):
        """
        Initialize the job manager with empty job store and thread lock.
        """
        # In-memory job storage: {job_id: {status, progress, output_path, error, created_at}}
        self.jobs: Dict[str, Dict[str, Any]] = {}

        # Lock for thread-safe access to the jobs dict
        self._lock = threading.Lock()

    def create_job(self) -> str:
        """
        Create a new job entry with "queued" status.

        Generates a UUID for the job and initializes its tracking data.
        The job must be started separately via submit().

        Returns:
            Unique job ID string (UUID4).
        """
        job_id = str(uuid.uuid4())
        with self._lock:
            self.jobs[job_id] = {
                "status": "queued",
                "progress": 0.0,
                "output_path": None,
                "error": None,
                "created_at": datetime.datetime.utcnow().isoformat(),
            }
        logger.info(f"Job created: {job_id}")
        return job_id

    def submit(self, job_id: str, target: Callable, args: tuple = ()):
        """
        Start executing a job in a background thread.

        The target callable is responsible for:
          1. Calling update_progress() to report progress
          2. Calling complete_job() on success
          3. Calling fail_job() on failure

        Args:
            job_id: Job ID (from create_job).
            target: Callable to execute (receives job_id as first arg).
            args:   Additional args passed to the target callable.
        """
        # Update status to running before starting thread
        with self._lock:
            if job_id in self.jobs:
                self.jobs[job_id]["status"] = "running"

        # Start background thread for the actual GPU work
        # daemon=True ensures threads don't block server shutdown
        thread = threading.Thread(
            target=target,
            args=(job_id, *args),
            daemon=True,
        )
        thread.start()
        logger.info(f"Job {job_id} submitted to background thread")

    def update_progress(self, job_id: str, progress: float):
        """
        Update the progress of a running job.

        Called by worker threads to report percentage completion.
        Progress is clamped to 0.0 – 1.0 range.

        Args:
            job_id:   Job ID to update.
            progress: Completion fraction (0.0 to 1.0).
        """
        with self._lock:
            if job_id in self.jobs:
                self.jobs[job_id]["progress"] = max(0.0, min(1.0, progress))

    def complete_job(self, job_id: str, output_path: str):
        """
        Mark a job as successfully completed.

        Args:
            job_id:      Job ID to mark as done.
            output_path: File path to the generated output (audio/video).
        """
        with self._lock:
            if job_id in self.jobs:
                self.jobs[job_id]["status"] = "done"
                self.jobs[job_id]["progress"] = 1.0
                self.jobs[job_id]["output_path"] = output_path
        logger.info(f"Job {job_id} completed: {output_path}")

    def fail_job(self, job_id: str, error: str):
        """
        Mark a job as failed with an error message.

        Args:
            job_id: Job ID to mark as failed.
            error:  Human-readable error description.
        """
        with self._lock:
            if job_id in self.jobs:
                self.jobs[job_id]["status"] = "error"
                self.jobs[job_id]["error"] = error
        logger.error(f"Job {job_id} failed: {error}")

    def get_status(self, job_id: str) -> Optional[Dict[str, Any]]:
        """
        Get the current status of a job.

        Returns a copy of the job data to prevent external mutation.

        Args:
            job_id: Job ID to query.

        Returns:
            Dict with status, progress, output_path, error.
            None if job_id doesn't exist.
        """
        with self._lock:
            job = self.jobs.get(job_id)
            return dict(job) if job else None

    def list_jobs(self) -> Dict[str, Dict[str, Any]]:
        """
        Get a snapshot of all jobs and their statuses.

        Returns a deep copy to prevent external mutation.

        Returns:
            Dict of all jobs: {job_id: {status, progress, ...}}.
        """
        with self._lock:
            return {k: dict(v) for k, v in self.jobs.items()}
