"""
Async Job Queue System for Background Processing

Supports:
- Background job scheduling
- Job state tracking
- Result persistence
- Progress reporting
- Error handling with retries
"""

import uuid
import json
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, Callable, List
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
from loguru import logger
import threading
from queue import Queue, Empty


class JobStatus(Enum):
    """Job status."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class JobProgress:
    """Job progress information."""
    current: int = 0
    total: int = 0
    percentage: float = 0.0
    message: str = ""
    status: JobStatus = JobStatus.PENDING

    def to_dict(self) -> Dict[str, Any]:
        return {
            "current": self.current,
            "total": self.total,
            "percentage": self.percentage,
            "message": self.message,
            "status": self.status.value,
        }


@dataclass
class JobResult:
    """Job execution result."""
    job_id: str
    status: JobStatus
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    result_data: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    error_type: Optional[str] = None
    retry_count: int = 0
    progress: JobProgress = field(default_factory=JobProgress)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "job_id": self.job_id,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "result_data": self.result_data,
            "error_message": self.error_message,
            "error_type": self.error_type,
            "retry_count": self.retry_count,
            "duration_seconds": (self.completed_at - self.started_at).total_seconds() if self.started_at and self.completed_at else None,
            "progress": self.progress.to_dict(),
        }

    def is_complete(self) -> bool:
        """Check if job is complete."""
        return self.status in [JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED]


@dataclass
class Job:
    """Async job."""
    job_id: str
    func: Callable
    args: tuple = field(default_factory=tuple)
    kwargs: Dict[str, Any] = field(default_factory=dict)
    max_retries: int = 3
    timeout_seconds: int = 300
    created_at: datetime = field(default_factory=datetime.now)
    result: Optional[JobResult] = None

    def execute(self, progress_callback: Optional[Callable[[JobProgress], None]] = None) -> JobResult:
        """Execute the job."""
        self.result = JobResult(
            job_id=self.job_id,
            status=JobStatus.RUNNING,
            created_at=self.created_at,
            started_at=datetime.now(),
        )

        retry_count = 0
        last_error = None

        while retry_count < self.max_retries:
            try:
                logger.info(f"Executing job {self.job_id} (attempt {retry_count + 1}/{self.max_retries})")
                
                # Execute with progress callback support
                if progress_callback:
                    result = self.func(*self.args, progress_callback=progress_callback, **self.kwargs)
                else:
                    result = self.func(*self.args, **self.kwargs)

                self.result.status = JobStatus.COMPLETED
                self.result.result_data = result if isinstance(result, dict) else {"result": result}
                self.result.completed_at = datetime.now()
                logger.info(f"Job {self.job_id} completed successfully")
                return self.result

            except Exception as e:
                last_error = e
                self.result.error_message = str(e)
                self.result.error_type = type(e).__name__
                self.result.retry_count = retry_count + 1

                if retry_count < self.max_retries - 1:
                    retry_count += 1
                    logger.warning(f"Job {self.job_id} failed, retrying ({retry_count}/{self.max_retries}): {e}")
                else:
                    break

        self.result.status = JobStatus.FAILED
        self.result.completed_at = datetime.now()
        logger.error(f"Job {self.job_id} failed after {self.max_retries} attempts: {last_error}")
        return self.result


class AsyncJobQueue:
    """
    Async job queue for background processing.
    Thread-safe with job result persistence.
    """

    def __init__(self, max_workers: int = 4, result_persistence_dir: Optional[str] = None):
        """Initialize job queue."""
        self.max_workers = max_workers
        self.job_queue: Queue = Queue()
        self.jobs: Dict[str, Job] = {}
        self.results: Dict[str, JobResult] = {}
        self.running = False
        self.workers = []

        self.result_persistence_dir = Path(result_persistence_dir) if result_persistence_dir else None
        if self.result_persistence_dir:
            self.result_persistence_dir.mkdir(parents=True, exist_ok=True)

        logger.info(f"AsyncJobQueue initialized with {max_workers} workers")

    def start(self):
        """Start worker threads."""
        if self.running:
            return

        self.running = True
        for i in range(self.max_workers):
            worker = threading.Thread(target=self._worker_loop, name=f"JobWorker-{i}", daemon=True)
            worker.start()
            self.workers.append(worker)
        logger.info(f"Started {self.max_workers} job workers")

    def stop(self):
        """Stop worker threads gracefully."""
        self.running = False
        for worker in self.workers:
            worker.join(timeout=5)
        logger.info("Job workers stopped")

    def submit(
        self,
        func: Callable,
        *args,
        job_id: Optional[str] = None,
        max_retries: int = 3,
        timeout_seconds: int = 300,
        progress_callback: Optional[Callable[[JobProgress], None]] = None,
        **kwargs
    ) -> str:
        """Submit a job for execution."""
        job_id = job_id or str(uuid.uuid4())
        job = Job(
            job_id=job_id,
            func=func,
            args=args,
            kwargs=kwargs,
            max_retries=max_retries,
            timeout_seconds=timeout_seconds,
        )

        self.jobs[job_id] = job
        self.job_queue.put((job, progress_callback))
        logger.info(f"Job {job_id} submitted")
        return job_id

    def _worker_loop(self):
        """Worker thread main loop."""
        while self.running:
            try:
                job, progress_callback = self.job_queue.get(timeout=1)
                result = job.execute(progress_callback)
                self.results[job.job_id] = result

                # Persist result if configured
                if self.result_persistence_dir:
                    self._save_result(result)

            except Empty:
                continue
            except Exception as e:
                logger.error(f"Worker error: {e}")

    def _save_result(self, result: JobResult):
        """Save job result to disk."""
        try:
            result_path = self.result_persistence_dir / f"{result.job_id}.json"
            result_path.write_text(json.dumps(result.to_dict(), default=str))
        except Exception as e:
            logger.error(f"Failed to persist job result {result.job_id}: {e}")

    def _load_result(self, job_id: str) -> Optional[JobResult]:
        """Load job result from disk."""
        try:
            result_path = self.result_persistence_dir / f"{job_id}.json"
            if result_path.exists():
                data = json.loads(result_path.read_text())
                return JobResult(
                    job_id=data["job_id"],
                    status=JobStatus[data["status"].upper()],
                    created_at=datetime.fromisoformat(data["created_at"]),
                    started_at=datetime.fromisoformat(data["started_at"]) if data["started_at"] else None,
                    completed_at=datetime.fromisoformat(data["completed_at"]) if data["completed_at"] else None,
                    result_data=data.get("result_data"),
                    error_message=data.get("error_message"),
                    error_type=data.get("error_type"),
                    retry_count=data.get("retry_count", 0),
                )
        except Exception as e:
            logger.warning(f"Failed to load job result {job_id}: {e}")
        return None

    def get_result(self, job_id: str) -> Optional[JobResult]:
        """Get job result."""
        # Check memory first
        if job_id in self.results:
            return self.results[job_id]

        # Check disk
        if self.result_persistence_dir:
            return self._load_result(job_id)

        return None

    def get_status(self, job_id: str) -> Optional[JobStatus]:
        """Get job status."""
        result = self.get_result(job_id)
        if result:
            return result.status
        if job_id in self.jobs:
            return JobStatus.PENDING
        return None

    def cancel_job(self, job_id: str) -> bool:
        """Cancel a pending job."""
        if job_id in self.jobs:
            result = self.get_result(job_id)
            if result and result.status == JobStatus.PENDING:
                self.results[job_id] = JobResult(
                    job_id=job_id,
                    status=JobStatus.CANCELLED,
                    created_at=self.jobs[job_id].created_at,
                    completed_at=datetime.now(),
                )
                logger.info(f"Job {job_id} cancelled")
                return True
        return False

    def get_queue_status(self) -> Dict[str, Any]:
        """Get overall queue status."""
        completed = sum(1 for r in self.results.values() if r.status == JobStatus.COMPLETED)
        failed = sum(1 for r in self.results.values() if r.status == JobStatus.FAILED)
        running = sum(1 for r in self.results.values() if r.status == JobStatus.RUNNING)
        pending = self.job_queue.qsize()

        return {
            "total_jobs": len(self.jobs),
            "completed": completed,
            "failed": failed,
            "running": running,
            "pending": pending,
            "max_workers": self.max_workers,
            "active_workers": len([w for w in self.workers if w.is_alive()]),
        }

    def get_recent_results(self, limit: int = 20) -> List[JobResult]:
        """Get recent job results."""
        results = sorted(
            self.results.values(),
            key=lambda r: r.completed_at or r.created_at,
            reverse=True
        )
        return results[:limit]


# Global job queue
_job_queue_instance: Optional[AsyncJobQueue] = None


def get_job_queue(max_workers: int = 4, persistence_dir: Optional[str] = None) -> AsyncJobQueue:
    """Get or create global job queue."""
    global _job_queue_instance
    if _job_queue_instance is None:
        _job_queue_instance = AsyncJobQueue(max_workers, persistence_dir)
        _job_queue_instance.start()
    return _job_queue_instance
