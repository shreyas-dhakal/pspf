import hashlib
import json
import uuid
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Query

from app.core.db import get_db
from app.core.security import OrgContext, require_org
from app.engines.normalisation.store import lock_org, require_owned
from app.jobs.celery_app import create_job, enqueue
from app.models import AssessmentScope
from sqlalchemy.orm import Session

Viewer = Annotated[OrgContext, Depends(require_org())]
Analyst = Annotated[OrgContext, Depends(require_org("analyst"))]
Admin = Annotated[OrgContext, Depends(require_org("admin"))]
Database = Annotated[Session, Depends(get_db)]
Page = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=200)]
Idempotency = Annotated[str | None, Header(alias="Idempotency-Key", max_length=128)]


def discovery_job(db, ctx, kind, *, params=None, key=None, scope_id=None):
    if scope_id:
        require_owned(db, AssessmentScope, ctx.organisation_id, scope_id)
    if key:
        lock_org(db, ctx.organisation_id)
        key = hashlib.sha256(f"{kind}:{scope_id}:{key}".encode()).hexdigest()
    job = create_job(db, ctx.organisation_id, kind, params=params, idempotency_key=key, created_by=ctx.user.id,
                     scope_id=scope_id)
    if job.params != params:
        raise HTTPException(409, "Idempotency key was used for a different request")
    if not job.celery_task_id and job.status == "queued":
        enqueue(job)
    return {"job_id": str(job.id)}, job


def request_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()
