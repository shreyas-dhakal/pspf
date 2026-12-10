import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import OrgContext, require_org
from app.engines.monitoring.events import emit_change_event
from app.engines.risk_assessment.apiutil import audit
from app.jobs.celery_app import create_job, enqueue
from app.models import Asset, Job

router = APIRouter()


@router.get("/status")
def status(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    q = select(Job).where(Job.organisation_id == ctx.organisation_id, Job.kind.in_(["monitoring.sweep", "monitoring.change_event"])).order_by(Job.created_at.desc()).limit(10)
    return {"schedule": "monitoring.sweep runs every 6 hours via Celery beat (stale evidence, expiring risk acceptances, overdue remediation, "
                        "missing information, policy deadlines)",
            "recent": [{"id": str(j.id), "kind": j.kind, "status": j.status, "result": j.result, "finished_at": j.finished_at} for j in db.scalars(q)]}


@router.post("/sweep", status_code=202)
def sweep(ctx: OrgContext = Depends(require_org("admin")), db: Session = Depends(get_db)):
    job = create_job(db, ctx.organisation_id, "monitoring.sweep", {}, created_by=ctx.user.id)
    enqueue(job)
    return {"job_id": str(job.id)}


class ChangeIn(BaseModel):
    kind: str = Field(min_length=3, max_length=64)
    asset_ids: list[uuid.UUID] = Field(min_length=1, max_length=5000)


@router.post("/change-events", status_code=202)
def change_event(body: ChangeIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    """Trigger the event-driven reassessment pipeline for assets whose underlying observations changed."""
    n = db.scalar(select(func.count()).select_from(Asset).where(Asset.organisation_id == ctx.organisation_id, Asset.id.in_(body.asset_ids)))
    if n != len(set(body.asset_ids)):
        raise HTTPException(422, "One or more assets do not exist in this organisation")
    audit(db, ctx, "monitoring.change_event_requested", "organisation", ctx.organisation_id, {"kind": body.kind, "assets": len(body.asset_ids)})
    res = emit_change_event(db, ctx.organisation_id, body.kind, body.asset_ids)
    db.commit()
    return res
