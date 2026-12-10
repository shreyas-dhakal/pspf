from app.core.db import SessionLocal
from app.engines.monitoring.sweeps import dispatch_sweeps
from app.jobs.celery_app import celery_app


@celery_app.task(name="app.engines.monitoring.tasks.sweep_all")
def sweep_all() -> int:
    with SessionLocal() as db:
        return dispatch_sweeps(db)
