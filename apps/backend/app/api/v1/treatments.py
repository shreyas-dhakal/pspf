from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.evidence import validate_evidence_refs
from app.core.security import OrgContext, require_org
from app.engines.dependency_graph.service import scoped
from app.engines.treatment.service import comparison, member
from app.jobs.celery_app import create_job, enqueue
from app.models import ApprovalRecord, RiskScenario, TreatmentAction, TreatmentOption

router = APIRouter()


def row_data(row):
    return jsonable_encoder({attr.key: getattr(row, attr.key) for attr in inspect(row).mapper.column_attrs
                             if attr.key != "organisation_id"})


def get_option(db, org, option_id, lock=False):
    query = scoped(TreatmentOption, org).filter_by(id=option_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, "Treatment option not found")
    return row


class Generate(BaseModel):
    scenario_id: UUID


class Edit(BaseModel):
    description: str | None = Field(default=None, min_length=1, max_length=4000)
    owner_id: UUID | None = None
    due_date: date | None = None
    effort_low: float | None = Field(default=None, ge=0, le=1e8)
    effort_expected: float | None = Field(default=None, ge=0, le=1e8)
    effort_high: float | None = Field(default=None, ge=0, le=1e8)
    cost_low: float | None = Field(default=None, ge=0, le=1e9)
    cost_expected: float | None = Field(default=None, ge=0, le=1e9)
    cost_high: float | None = Field(default=None, ge=0, le=1e9)
    duration_weeks: int | None = Field(default=None, ge=1, le=520)
    expected_risk_reduction: float | None = Field(default=None, ge=0, le=1e6)
    expected_remaining_risk: str | None = Field(default=None, max_length=1000)
    estimate_evidence_ids: list[str] | None = Field(default=None, max_length=100)


class Decision(BaseModel):
    decision: Literal["requested", "approved", "rejected"]
    comment: str = Field(min_length=1, max_length=4000)
    expires_on: date | None = None


class Action(BaseModel):
    description: str = Field(min_length=1, max_length=4000)
    owner_id: UUID | None = None
    due_date: date | None = None


class Track(BaseModel):
    status: Literal["todo", "in_progress", "implemented", "verified"]
    verification_evidence_id: UUID | None = None


def ensure_member(db, org, owner):
    if owner is not None and member(db, org, owner) is None:
        raise HTTPException(404, "Owner is not a member of this organisation")


@router.get("")
def list_options(scenario_id: UUID | None = None, page: int = Query(1, ge=1),
                 page_size: int = Query(50, ge=1, le=200), ctx: OrgContext = Depends(require_org()),
                 db: Session = Depends(get_db)):
    query = scoped(TreatmentOption, ctx.organisation_id)
    if scenario_id:
        query = query.filter_by(scenario_id=scenario_id)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(TreatmentOption.created_at.desc(), TreatmentOption.id)
                      .offset((page - 1) * page_size).limit(page_size))
    return {"items": [row_data(row) for row in rows], "total": total, "page": page, "page_size": page_size}


@router.post("/generate", status_code=202)
def generate(body: Generate, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    scenario = db.scalar(scoped(RiskScenario, ctx.organisation_id).filter_by(id=body.scenario_id))
    if scenario is None:
        raise HTTPException(404, "Risk scenario not found")
    job = create_job(db, ctx.organisation_id, "treatment.generate", body.model_dump(mode="json"),
                     created_by=ctx.user.id, scope_id=scenario.scope_id)
    enqueue(job)
    return {"job_id": str(job.id)}


@router.get("/compare/{scenario_id}")
def compare(scenario_id: UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    if db.scalar(scoped(RiskScenario, ctx.organisation_id).filter_by(id=scenario_id)) is None:
        raise HTTPException(404, "Risk scenario not found")
    options = list(db.scalars(scoped(TreatmentOption, ctx.organisation_id).filter_by(scenario_id=scenario_id)))
    return {"options": [row_data(option) for option in options], **comparison(options)}


@router.get("/{option_id}")
def detail(option_id: UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    org = ctx.organisation_id
    row = get_option(db, org, option_id)
    actions = db.scalars(scoped(TreatmentAction, org).filter_by(option_id=row.id).order_by(TreatmentAction.created_at))
    approvals = db.scalars(scoped(ApprovalRecord, org).where(
        ApprovalRecord.target_id == row.id, ApprovalRecord.target_type.in_(["treatment", "risk_acceptance"]),
    ).order_by(ApprovalRecord.created_at))
    return {**row_data(row), "actions": [row_data(a) for a in actions], "approvals": [row_data(a) for a in approvals]}


@router.patch("/{option_id}")
def edit(option_id: UUID, body: Edit, ctx: OrgContext = Depends(require_org("analyst")),
         db: Session = Depends(get_db)):
    org = ctx.organisation_id
    row = get_option(db, org, option_id, lock=True)
    values = body.model_dump(exclude_unset=True)
    ensure_member(db, org, values.get("owner_id"))
    detail_updates = {key: values.pop(key) for key in (
        "duration_weeks", "cost_expected", "expected_remaining_risk", "estimate_evidence_ids",
    ) if key in values}
    if "description" in values and values["description"] is None:
        raise HTTPException(422, "Description cannot be null")
    if row.status not in {"proposed", "rejected"} and (set(values) - {"owner_id", "due_date"} or detail_updates):
        raise HTTPException(409, "Request a new review before changing approved content or estimates")
    details = {**(row.details or {}), **detail_updates}
    refs = details.get("estimate_evidence_ids") or []
    try:
        validate_evidence_refs(db, org, refs)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    estimates = ("effort_low", "effort_expected", "effort_high", "cost_low", "cost_high", "expected_risk_reduction")
    if not refs and (any(values.get(key, getattr(row, key)) is not None for key in estimates)
                     or any(details.get(key) is not None for key in (
                         "duration_weeks", "cost_expected", "expected_remaining_risk"))):
        raise HTTPException(422, "Estimate evidence is required")
    for group in (("effort_low", "effort_expected", "effort_high"), ("cost_low", "cost_expected", "cost_high")):
        ordered = [details.get(key) if key == "cost_expected" else values.get(key, getattr(row, key))
                   for key in group]
        known = [value for value in ordered if value is not None]
        if known != sorted(known):
            raise HTTPException(422, "Estimate ranges must be ordered low, expected, high")
    for key, value in values.items():
        setattr(row, key, value)
    row.details = details
    db.commit()
    return row_data(row)


@router.post("/{option_id}/review")
def review(option_id: UUID, body: Decision, ctx: OrgContext = Depends(require_org("approver")),
           db: Session = Depends(get_db)):
    from datetime import UTC, datetime, time

    org = ctx.organisation_id
    row = get_option(db, org, option_id, lock=True)
    if row.status in {"in_progress", "implemented", "verified"}:
        raise HTTPException(409, "Implementation has started")
    if row.kind == "accept" and body.decision == "approved" and (
        not body.expires_on or body.expires_on <= date.today()
    ):
        raise HTTPException(422, "Risk acceptance requires a future expiry")
    expiry = datetime.combine(body.expires_on, time.max, tzinfo=UTC) if body.expires_on else None
    db.add(ApprovalRecord(organisation_id=org, target_id=row.id,
                          target_type="risk_acceptance" if row.kind == "accept" else "treatment",
                          decision=body.decision, decided_by=ctx.user.id, comment=body.comment, expires_at=expiry))
    row.status = "proposed" if body.decision == "requested" else body.decision
    db.commit()
    return row_data(row)


@router.post("/{option_id}/actions", status_code=201)
def create_action(option_id: UUID, body: Action, ctx: OrgContext = Depends(require_org("analyst")),
                  db: Session = Depends(get_db)):
    org = ctx.organisation_id
    row = get_option(db, org, option_id, lock=True)
    if row.status not in {"approved", "in_progress"} or row.kind == "accept":
        raise HTTPException(409, "Actions require an approved implementation option")
    ensure_member(db, org, body.owner_id)
    action = TreatmentAction(organisation_id=org, option_id=option_id, **body.model_dump())
    db.add(action)
    db.commit()
    return row_data(action)


@router.patch("/{option_id}/actions/{action_id}")
def track(option_id: UUID, action_id: UUID, body: Track, ctx: OrgContext = Depends(require_org("analyst")),
          db: Session = Depends(get_db)):
    org = ctx.organisation_id
    row = get_option(db, org, option_id, lock=True)
    if row.status not in {"approved", "in_progress", "implemented", "verified"}:
        raise HTTPException(409, "Approve the option before tracking implementation")
    action = db.scalar(scoped(TreatmentAction, org).filter_by(id=action_id, option_id=option_id))
    if action is None:
        raise HTTPException(404, "Treatment action not found")
    if body.status == "verified" and body.verification_evidence_id is None:
        raise HTTPException(422, "Verification evidence is required")
    if body.verification_evidence_id:
        try:
            validate_evidence_refs(db, org, [str(body.verification_evidence_id)])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    action.status, action.verification_evidence_id = body.status, body.verification_evidence_id
    states = set(db.scalars(scoped(TreatmentAction, org).filter_by(option_id=option_id)
                            .with_only_columns(TreatmentAction.status)))
    if states == {"verified"}:
        row.status = "verified"
    elif states <= {"verified", "implemented"}:
        row.status = "implemented"
    else:
        row.status = "in_progress"
    db.commit()
    return row_data(action)

