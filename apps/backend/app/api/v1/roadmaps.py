from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.treatments import row_data
from app.core.db import get_db
from app.core.security import OrgContext, require_org
from app.engines.dependency_graph.service import scoped
from app.engines.optimisation.baseline import within
from app.engines.optimisation.solver import Constraints
from app.jobs.celery_app import create_job, enqueue
from app.models import AssessmentScope, ReductionTarget, RemediationProject, Roadmap, RoadmapMilestone

router = APIRouter()


class Optimise(BaseModel):
    name: str = Field(default="Remediation roadmap", min_length=1, max_length=255)
    scope_id: UUID | None = None
    constraints: Constraints
    target_ids: set[UUID] = Field(default_factory=set, max_length=100)


def require_scope(db, org, scope_id):
    if scope_id and db.scalar(scoped(AssessmentScope, org).filter_by(id=scope_id)) is None:
        raise HTTPException(404, "Assessment scope not found")


def page_response(db, query, model, page, page_size):
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(model.created_at.desc(), model.id).offset((page - 1) * page_size)
                      .limit(page_size))
    return {"items": [row_data(row) for row in rows], "total": total, "page": page, "page_size": page_size}


@router.get("")
def list_roadmaps(scope_id: UUID | None = None, page: int = Query(1, ge=1),
                  page_size: int = Query(50, ge=1, le=200), ctx: OrgContext = Depends(require_org()),
                  db: Session = Depends(get_db)):
    return page_response(db, within(scoped(Roadmap, ctx.organisation_id), Roadmap, scope_id),
                         Roadmap, page, page_size)


@router.get("/projects")
def list_projects(scope_id: UUID | None = None, page: int = Query(1, ge=1),
                  page_size: int = Query(50, ge=1, le=200), ctx: OrgContext = Depends(require_org()),
                  db: Session = Depends(get_db)):
    return page_response(db, within(scoped(RemediationProject, ctx.organisation_id), RemediationProject, scope_id),
                         RemediationProject, page, page_size)


def enqueue_optimisation(body, ctx, db):
    org, scope_id = ctx.organisation_id, body.scope_id
    require_scope(db, org, scope_id)
    targets = list(db.scalars(scoped(ReductionTarget, org).where(
        ReductionTarget.id.in_(body.target_ids),
    ).filter_by(scope_id=scope_id)))
    if len(targets) != len(body.target_ids):
        raise HTTPException(404, "Reduction target not found in this scope")
    if any(target.target_value is None for target in targets):
        raise HTTPException(422, "Set a target value before evaluating feasibility")
    rules = set(body.constraints.project_rules)
    if rules:
        found = set(db.scalars(within(scoped(RemediationProject, org).where(
            RemediationProject.id.in_(rules),
        ), RemediationProject, scope_id).with_only_columns(RemediationProject.id)))
        if found != rules:
            raise HTTPException(404, "Project rules reference a project outside the candidate scope")
    job = create_job(db, org, "roadmap.optimise", body.model_dump(mode="json"), scope_id=scope_id,
                     created_by=ctx.user.id)
    enqueue(job)
    return {"job_id": str(job.id)}


@router.post("/optimise", status_code=202)
def optimise(body: Optimise, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    return enqueue_optimisation(body, ctx, db)


def get_roadmap(db, org, roadmap_id):
    row = db.scalar(scoped(Roadmap, org).filter_by(id=roadmap_id))
    if row is None:
        raise HTTPException(404, "Roadmap not found")
    return row


@router.get("/{roadmap_id}")
@router.get("/{roadmap_id}/schedule")
def detail(roadmap_id: UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    org = ctx.organisation_id
    row = get_roadmap(db, org, roadmap_id)
    milestones = db.scalars(scoped(RoadmapMilestone, org).filter_by(roadmap_id=roadmap_id)
                            .order_by(RoadmapMilestone.start_date, RoadmapMilestone.id))
    return {**row_data(row), "milestones": [row_data(entry) for entry in milestones]}


@router.get("/{roadmap_id}/scenarios")
def scenarios(roadmap_id: UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    row = get_roadmap(db, ctx.organisation_id, roadmap_id)
    job_id = row.constraints.get("job_id")
    if not job_id:
        return {"items": [row_data(row)]}
    rows = db.scalars(scoped(Roadmap, ctx.organisation_id).where(
        Roadmap.constraints["job_id"].as_string() == job_id,
    ).order_by(Roadmap.scenario))
    return {"items": [row_data(entry) for entry in rows]}


@router.post("/{roadmap_id}/recalculate", status_code=202)
def recalculate(roadmap_id: UUID, body: Constraints, ctx: OrgContext = Depends(require_org("analyst")),
                db: Session = Depends(get_db)):
    row = get_roadmap(db, ctx.organisation_id, roadmap_id)
    request = Optimise(name=row.name, scope_id=row.scope_id, constraints=body,
                       target_ids=row.constraints.get("target_ids", []))
    return enqueue_optimisation(request, ctx, db)

