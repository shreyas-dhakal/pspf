import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import OrgContext, require_org
from app.models import Job

router = APIRouter()


def _out(j: Job) -> dict:
    return {"id": str(j.id), "kind": j.kind, "status": j.status, "progress": j.progress, "message": j.message,
            "error": j.error, "result": j.result, "attempts": j.attempts,
            "created_at": j.created_at, "started_at": j.started_at, "finished_at": j.finished_at}


@router.get("")
def list_jobs(kind: str | None = None, limit: int = 50, ctx: OrgContext = Depends(require_org()),
              db: Session = Depends(get_db)):
    q = select(Job).where(Job.organisation_id == ctx.organisation_id).order_by(Job.created_at.desc()).limit(limit)
    if kind:
        q = q.where(Job.kind == kind)
    return [_out(j) for j in db.scalars(q)]


@router.get("/{job_id}")
def get_job(job_id: uuid.UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    j = db.scalar(select(Job).where(Job.id == job_id, Job.organisation_id == ctx.organisation_id))
    if not j:
        raise HTTPException(404, "Job not found")
    return _out(j)


@router.post("/{job_id}/cancel")
def cancel_job(job_id: uuid.UUID, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    j = db.scalar(select(Job).where(Job.id == job_id, Job.organisation_id == ctx.organisation_id))
    if not j:
        raise HTTPException(404, "Job not found")
    if j.status in ("queued", "running"):
        j.status = "cancelled"
        db.commit()
    return _out(j)
