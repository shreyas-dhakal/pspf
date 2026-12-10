from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.v1.roadmaps import page_response, require_scope
from app.api.v1.treatments import row_data
from app.core.db import get_db
from app.core.evidence import record_evidence, validate_evidence_refs
from app.core.security import OrgContext, require_org
from app.engines.dependency_graph.service import scoped
from app.engines.optimisation.baseline import within
from app.jobs.celery_app import create_job, enqueue
from app.models import RationalisationCandidate

router = APIRouter()


class Generate(BaseModel):
    scope_id: UUID | None = None


class Review(BaseModel):
    decision: Literal["candidate", "verified", "rejected", "actioned"]
    justification: str = Field(min_length=1, max_length=4000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=100)
    verified_redundant_asset_ids: set[UUID] = Field(default_factory=set, max_length=100)


def get_candidate(db, org, candidate_id, lock=False):
    query = scoped(RationalisationCandidate, org).filter_by(id=candidate_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, "Rationalisation candidate not found")
    return row


@router.get("")
def candidates(scope_id: UUID | None = None, review_status: str | None = None,
               page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
               ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    query = within(scoped(RationalisationCandidate, ctx.organisation_id), RationalisationCandidate, scope_id)
    if review_status:
        query = query.filter_by(review_status=review_status)
    return page_response(db, query, RationalisationCandidate, page, page_size)


@router.post("/generate", status_code=202)
def generate(body: Generate, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    require_scope(db, ctx.organisation_id, body.scope_id)
    job = create_job(db, ctx.organisation_id, "rationalisation.generate", created_by=ctx.user.id,
                     scope_id=body.scope_id)
    enqueue(job)
    return {"job_id": str(job.id)}


@router.get("/{candidate_id}")
def detail(candidate_id: UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    return row_data(get_candidate(db, ctx.organisation_id, candidate_id))


@router.patch("/{candidate_id}")
@router.post("/{candidate_id}/review")
def review(candidate_id: UUID, body: Review, ctx: OrgContext = Depends(require_org("analyst")),
           db: Session = Depends(get_db)):
    org = ctx.organisation_id
    row = get_candidate(db, org, candidate_id, lock=True)
    if body.decision == "actioned" and row.review_status != "verified":
        raise HTTPException(409, "Verify the candidate before recording action")
    if body.decision in {"verified", "actioned"} and not body.evidence_ids:
        raise HTTPException(422, "Verification or action evidence is required")
    redundant = set(map(str, body.verified_redundant_asset_ids))
    if redundant and (body.decision != "verified" or not redundant <= set(row.application_asset_ids)):
        raise HTTPException(422, "Only affected applications can be marked redundant during verification")
    try:
        validate_evidence_refs(db, org, body.evidence_ids)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    evidence = record_evidence(
        db, organisation_id=org, scope_id=row.scope_id, collector="rationalisation", kind="assertion",
        source_type="manual", source_identifier=f"rationalisation-review:{row.id}",
        content={"decision": body.decision, "justification": body.justification,
                 "actor_user_id": str(ctx.user.id), "verified_redundant_asset_ids": sorted(redundant)},
        reference_ids=body.evidence_ids, link_to=[("rationalisation", row.id, "context")],
    )
    previous = row.signals or {}
    row.signals = {
        **previous, "review_evidence_ids": [*previous.get("review_evidence_ids", []), str(evidence.id)],
        "verified_redundant_asset_ids": sorted(redundant), "review_justification": body.justification,
    }
    row.review_status = body.decision
    db.commit()
    return row_data(row)

