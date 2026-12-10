from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.v1.roadmaps import Optimise, enqueue_optimisation, page_response, require_scope
from app.api.v1.treatments import row_data
from app.core.db import get_db
from app.core.security import OrgContext, require_org
from app.engines.dependency_graph.service import scoped
from app.engines.optimisation.baseline import TARGETS, measure, recorded_reductions, within
from app.engines.optimisation.solver import Constraints
from app.models import ReductionTarget

router = APIRouter()

Metric = Literal["unsupported_public_facing", "critical_legacy", "confirmed_legacy", "unacceptable_risk",
                 "shared_unsupported", "redundant_technology"]


class TargetInput(BaseModel):
    kind: Metric
    description: str | None = Field(default=None, min_length=1, max_length=4000)
    target_value: int = Field(ge=1, le=1_000_000, description="Number of baseline instances to reduce")
    scope_id: UUID | None = None
    due_date: date | None = None


class TargetEdit(BaseModel):
    target_value: int = Field(ge=1, le=1_000_000)
    due_date: date | None = None


class Proposal(BaseModel):
    scope_id: UUID | None = None


@router.get("")
def list_targets(scope_id: UUID | None = None, page: int = Query(1, ge=1),
                 page_size: int = Query(50, ge=1, le=200), ctx: OrgContext = Depends(require_org()),
                 db: Session = Depends(get_db)):
    return page_response(db, within(scoped(ReductionTarget, ctx.organisation_id), ReductionTarget, scope_id),
                         ReductionTarget, page, page_size)


@router.get("/baseline")
def baseline(scope_id: UUID | None = None, ctx: OrgContext = Depends(require_org()),
             db: Session = Depends(get_db)):
    require_scope(db, ctx.organisation_id, scope_id)
    return measure(db, ctx.organisation_id, scope_id)


def proposals(snapshot):
    return [{"kind": kind, "description": description, "target_value": None,
             "baseline_value": len(snapshot["target_cohorts"][kind]),
             "status": "draft", "requires": ["Choose a reduction count and review feasibility"]}
            for kind, description in TARGETS.items() if snapshot["target_cohorts"][kind]]


@router.get("/proposed")
def proposed(scope_id: UUID | None = None, ctx: OrgContext = Depends(require_org()),
             db: Session = Depends(get_db)):
    snapshot = baseline(scope_id, ctx, db)
    return {"items": proposals(snapshot), "baseline_snapshot": snapshot}


@router.post("/proposed", status_code=201)
def freeze_proposals(body: Proposal, ctx: OrgContext = Depends(require_org("analyst")),
                     db: Session = Depends(get_db)):
    snapshot = baseline(body.scope_id, ctx, db)
    rows = [ReductionTarget(organisation_id=ctx.organisation_id, scope_id=body.scope_id,
                            kind=item["kind"], description=item["description"],
                            baseline_snapshot=snapshot, origin="proposed") for item in proposals(snapshot)]
    db.add_all(rows)
    db.commit()
    return {"items": [row_data(row) for row in rows]}


@router.post("", status_code=201)
def create_target(body: TargetInput, ctx: OrgContext = Depends(require_org("analyst")),
                  db: Session = Depends(get_db)):
    snapshot = baseline(body.scope_id, ctx, db)
    row = ReductionTarget(organisation_id=ctx.organisation_id, scope_id=body.scope_id, kind=body.kind,
                          description=body.description or TARGETS[body.kind], target_value=body.target_value,
                          due_date=body.due_date, baseline_snapshot=snapshot, origin="user")
    db.add(row)
    db.commit()
    return row_data(row)


def get_target(db, org, target_id, lock=False):
    query = scoped(ReductionTarget, org).filter_by(id=target_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, "Reduction target not found")
    return row


@router.get("/{target_id}")
def detail(target_id: UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    org = ctx.organisation_id
    row = get_target(db, org, target_id)
    cohort = row.baseline_snapshot.get("target_cohorts", {}).get(row.kind, [])
    achieved = recorded_reductions(db, org, row.scope_id, row.kind, cohort)
    return {**row_data(row), "progress": {
        "frozen_baseline_count": len(cohort), "recorded_reductions": len(achieved),
        "reduced_instance_ids": sorted(achieved),
    }}


@router.patch("/{target_id}")
def edit(target_id: UUID, body: TargetEdit, ctx: OrgContext = Depends(require_org("analyst")),
         db: Session = Depends(get_db)):
    row = get_target(db, ctx.organisation_id, target_id, lock=True)
    row.target_value, row.due_date = body.target_value, body.due_date
    db.commit()
    return row_data(row)


@router.post("/{target_id}/feasibility", status_code=202)
def feasibility(target_id: UUID, body: Constraints, ctx: OrgContext = Depends(require_org("analyst")),
                db: Session = Depends(get_db)):
    row = get_target(db, ctx.organisation_id, target_id)
    return enqueue_optimisation(Optimise(name=f"Feasibility: {row.kind}", scope_id=row.scope_id,
                                         constraints=body, target_ids={row.id}), ctx, db)

