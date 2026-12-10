"""Celery app + job-tracking contract.

Pattern for every long-running operation:
    job = create_job(db, org_id, kind="scan.syft", params={...}, idempotency_key=...)
    run_job.delay(str(job.id))          # dispatches to HANDLERS[kind]
Handlers are registered with @register("kind") in the owning module and receive (job_id) and use
`JobContext` to report progress. Modules register handlers by importing in `app/jobs/handlers.py`.
"""
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from celery import Celery
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import Job

settings = get_settings()
celery_app = Celery("legacyintel", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_default_queue="default",
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_routes={"app.jobs.celery_app.run_job": {"queue": "default"}},
    beat_schedule={},  # modules add entries in app/jobs/schedule.py (imported below)
)

HANDLERS: dict[str, Callable[["JobContext"], dict | None]] = {}


def register(kind: str):
    def deco(fn):
        HANDLERS[kind] = fn
        return fn

    return deco


class JobContext:
    def __init__(self, db: Session, job: Job):
        self.db, self.job = db, job

    @property
    def organisation_id(self) -> uuid.UUID:
        return self.job.organisation_id

    @property
    def params(self) -> dict:
        return self.job.params or {}

    def progress(self, fraction: float, message: str | None = None) -> None:
        self.db.refresh(self.job)
        if self.job.status == "cancelled":
            raise JobCancelled()
        self.job.progress = max(0.0, min(1.0, fraction))
        if message:
            self.job.message = message
        self.db.commit()


class JobCancelled(Exception):
    pass


def create_job(db: Session, organisation_id: uuid.UUID, kind: str, params: dict | None = None,
               idempotency_key: str | None = None, created_by: uuid.UUID | None = None,
               scope_id: uuid.UUID | None = None) -> Job:
    if idempotency_key:
        existing = db.scalar(select(Job).where(Job.organisation_id == organisation_id,
                                               Job.idempotency_key == idempotency_key,
                                               Job.status.in_(["queued", "running", "succeeded"])))
        if existing:
            return existing
    job = Job(organisation_id=organisation_id, kind=kind, params=params, idempotency_key=idempotency_key,
              created_by=created_by, scope_id=scope_id)
    db.add(job)
    db.commit()
    return job


def enqueue(job: Job) -> None:
    res = run_job.delay(str(job.id))
    with SessionLocal() as db:
        j = db.get(Job, job.id)
        j.celery_task_id = res.id
        db.commit()


@celery_app.task(name="app.jobs.celery_app.run_job", bind=True, max_retries=2)
def run_job(self, job_id: str):
    import app.jobs.handlers  # noqa: F401  (registers all handlers)

    with SessionLocal() as db:
        job = db.get(Job, uuid.UUID(job_id))
        if not job or job.status == "cancelled":
            return
        job.status, job.started_at, job.attempts = "running", datetime.now(UTC), job.attempts + 1
        db.commit()
        handler = HANDLERS.get(job.kind)
        try:
            if not handler:
                raise RuntimeError(f"No handler registered for job kind '{job.kind}'")
            result = handler(JobContext(db, job)) or {}
            job.status, job.progress, job.result = "succeeded", 1.0, result
        except JobCancelled:
            job.status = "cancelled"
        except Exception as exc:  # noqa: BLE001
            job.status, job.error = "failed", f"{type(exc).__name__}: {exc}"
        job.finished_at = datetime.now(UTC)
        db.commit()


try:
    import app.jobs.schedule  # noqa: F401
except ImportError:
    pass
