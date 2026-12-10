from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.evidence import record_evidence, validate_evidence_refs
from app.core.security import OrgContext, require_org
from app.engines.dependency_graph.imports import RelationshipImport, RelationshipInput
from app.engines.dependency_graph.relationships import attach, out, store
from app.engines.dependency_graph.service import evidence_for, load_graph, scoped
from app.jobs.celery_app import create_job, enqueue
from app.models import AssetRelationship

router = APIRouter()


class Manual(RelationshipInput):
    justification: str = Field(min_length=1, max_length=4000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=100)


class Review(BaseModel):
    decision: Literal["confirmed", "rejected"]
    justification: str = Field(min_length=1, max_length=4000)


def get_row(db, org, row_id, lock=False):
    query = scoped(AssetRelationship, org).where(AssetRelationship.id == row_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, "Relationship not found")
    return row


@router.get("")
def list_relationships(page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                       ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    query = scoped(AssetRelationship, ctx.organisation_id)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = list(db.scalars(query.order_by(AssetRelationship.created_at.desc(), AssetRelationship.id)
                           .offset((page - 1) * page_size).limit(page_size)))
    evidence = evidence_for(db, ctx.organisation_id, [row.id for row in rows])
    return {"items": [out(row, evidence[row.id]) for row in rows], "total": total,
            "page": page, "page_size": page_size}


@router.post("", status_code=201)
def add(body: Manual, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    org = ctx.organisation_id
    try:
        ids = validate_evidence_refs(db, org, body.evidence_ids)
        row = store(db, org, load_graph(db, org), body, "confirmed",
                    {"source_identifier": f"manual:{body.source_node_id}:{body.target_node_id}",
                     "justification": body.justification}, "manual", ids, str(ctx.user.id))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if row.review_status != "rejected":
        row.provenance, row.review_status = "confirmed", "confirmed"
    db.commit()
    return out(row, evidence_for(db, org, [row.id])[row.id])


@router.post("/import", status_code=202)
def import_relationships(body: RelationshipImport, ctx: OrgContext = Depends(require_org("analyst")),
                         db: Session = Depends(get_db)):
    params = body.model_dump(mode="json")
    if len(body.model_dump_json().encode()) > 2_000_000:
        raise HTTPException(413, "Relationship import exceeds 2 MB")
    job = create_job(db, ctx.organisation_id, "graph.import", params, created_by=ctx.user.id)
    enqueue(job)
    return {"job_id": str(job.id)}


@router.get("/{row_id}")
def detail(row_id: UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    row = get_row(db, ctx.organisation_id, row_id)
    return out(row, evidence_for(db, ctx.organisation_id, [row.id])[row.id])


@router.patch("/{row_id}")
@router.post("/{row_id}/review")
def review(row_id: UUID, body: Review, ctx: OrgContext = Depends(require_org("analyst")),
           db: Session = Depends(get_db)):
    org = ctx.organisation_id
    row = get_row(db, org, row_id, lock=True)
    row.review_status = body.decision
    if body.decision == "confirmed":
        row.provenance = "confirmed"
    evidence = record_evidence(
        db, organisation_id=org, source_type="manual", source_identifier=f"relationship-review:{row_id}",
        collector="dependency_graph", kind="assertion",
        content={**body.model_dump(), "actor": str(ctx.user.id)},
    )
    attach(db, org, row.id, [evidence.id], "supports" if body.decision == "confirmed" else "contradicts")
    db.commit()
    return out(row, evidence_for(db, org, [row.id])[row.id])


@router.delete("/{row_id}")
def reject(row_id: UUID, justification: str = Query(min_length=1, max_length=4000),
           ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    return review(row_id, Review(decision="rejected", justification=justification), ctx, db)

