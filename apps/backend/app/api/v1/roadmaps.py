from calendar import monthrange
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, TypeAdapter, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.treatments import row_data
from app.core.db import get_db
from app.core.security import OrgContext, require_org
from app.engines.dependency_graph.service import scoped
from app.engines.optimisation.baseline import within
from app.engines.optimisation.solver import Constraints, Scenario
from app.jobs.celery_app import create_job, enqueue
from app.models import (
    ApprovalRecord,
    AssessmentScope,
    ReductionTarget,
    RemediationProject,
    Roadmap,
    RoadmapMilestone,
    TreatmentOption,
)

router = APIRouter()


class Optimise(BaseModel):
    name: str = Field(default="Remediation roadmap", min_length=1, max_length=255)
    scope_id: UUID | None = None
    constraints: Constraints
    target_ids: set[UUID] = Field(default_factory=set, max_length=100)
    scenario: Scenario = "expected"
    horizon_months: int | None = None
    risk_tolerance: Literal["low", "medium", "high"] | None = None

    @model_validator(mode="before")
    @classmethod
    def monthly_form(cls, data):
        if not isinstance(data, dict) or not isinstance(data.get("constraints"), dict):
            return data
        constraints = data["constraints"]
        if "horizon_weeks" in constraints or "horizon_months" not in constraints:
            return data
        months = constraints["horizon_months"]
        if not isinstance(months, int) or isinstance(months, bool) or not 1 <= months <= 120:
            raise ValueError("Planning horizon must be between 1 and 120 months")
        start = TypeAdapter(date).validate_python(constraints["start_date"]) if constraints.get("start_date") else date.today()
        if start.year > 9980:
            raise ValueError("Start date is too late for the planning horizon")
        offset = start.month - 1 + months
        year, month = start.year + offset // 12, 1 + offset % 12
        end = start.replace(year=year, month=month, day=min(start.day, monthrange(year, month)[1]))
        capacity = constraints.get("capacity")
        if not isinstance(capacity, (int, float)) or isinstance(capacity, bool):
            raise ValueError("Provide numeric monthly engineering capacity")  # noqa: TRY004
        tolerance = constraints.get("risk_tolerance")
        if tolerance is not None and tolerance not in ("low", "medium", "high"):
            raise ValueError("Risk tolerance must be low, medium or high")
        risk_weight = {"low": 4, "medium": 2, "high": 1}.get(tolerance, 1)
        return {**data, "horizon_months": months, "risk_tolerance": tolerance, "constraints": {
            **constraints, "start_date": start, "horizon_weeks": min(520, (end - start).days // 7),
            "capacity": capacity * months, "max_concurrent": constraints.get("max_concurrent", 1),
            "risk_weight": constraints.get("risk_weight", risk_weight),
        }}


class ProjectStatus(BaseModel):
    status: Literal["candidate", "selected", "approved", "in_progress", "done"]
    comment: str | None = Field(default=None, max_length=4000)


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


@router.patch("/projects/{project_id}")
def update_project(project_id: UUID, body: ProjectStatus, ctx: OrgContext = Depends(require_org("approver")),
                   db: Session = Depends(get_db)):
    from app.engines.treatment.service import parse_ids

    org = ctx.organisation_id
    row = db.scalar(scoped(RemediationProject, org).filter_by(id=project_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Remediation project not found")
    transitions = {
        "candidate": {"selected", "approved"}, "selected": {"candidate", "approved"},
        "approved": {"in_progress"}, "in_progress": {"done"}, "done": set(),
    }
    if body.status != row.status and body.status not in transitions.get(row.status, set()):
        raise HTTPException(409, "Project status transition is not available")
    if body.status == "approved" and row.status != "approved":
        ids = parse_ids(row.option_ids)
        approved = set(db.scalars(scoped(TreatmentOption, org).where(
            TreatmentOption.id.in_(ids), TreatmentOption.status.in_(["approved", "in_progress", "implemented", "verified"]),
        ).with_only_columns(TreatmentOption.id)))
        if approved != ids:
            raise HTTPException(409, "Approve the associated treatment options first")
        db.add(ApprovalRecord(organisation_id=org, target_type="project", target_id=row.id,
                              decision="approved", decided_by=ctx.user.id, comment=body.comment))
    row.status = body.status
    db.commit()
    return row_data(row)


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
    milestones = list(db.scalars(scoped(RoadmapMilestone, org).filter_by(roadmap_id=roadmap_id)
                                 .order_by(RoadmapMilestone.start_date, RoadmapMilestone.id)))
    projects = db.scalars(scoped(RemediationProject, org).where(
        RemediationProject.id.in_([item.project_id for item in milestones if item.project_id]),
    ).order_by(RemediationProject.id))
    scheduled = {item["project_id"]: item for item in (row.solver_result or {}).get("schedule", [])}
    return {
        **row_data(row), "milestones": [row_data(entry) for entry in milestones],
        "projects": [{**row_data(project), "depends_on": scheduled.get(str(project.id), {}).get(
            "depends_on", project.depends_on,
        )} for project in projects],
    }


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

