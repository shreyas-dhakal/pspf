import hashlib
from datetime import UTC, date, datetime, time
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from fastapi.encoders import jsonable_encoder
from pydantic import AliasChoices, BaseModel, Field
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.evidence import record_evidence, validate_evidence_refs
from app.core.security import ROLE_RANK, OrgContext, require_org
from app.core.storage import put_bytes
from app.engines.dependency_graph.service import scoped
from app.engines.treatment.service import comparison, member
from app.jobs.celery_app import create_job, enqueue
from app.models import (
    ApprovalRecord,
    Evidence,
    RiskAssessment,
    RiskScenario,
    TreatmentAction,
    TreatmentOption,
    User,
)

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
    owner_id: UUID | str | None = Field(default=None, validation_alias=AliasChoices("owner_id", "owner"))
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
    status: Literal["proposed", "approved", "rejected", "in_progress", "implemented", "verified"] | None = None
    justification: str | None = Field(default=None, max_length=4000)


class Decision(BaseModel):
    decision: Literal["requested", "approved", "rejected"]
    comment: str = Field(min_length=1, max_length=4000)
    expires_on: date | None = None


class Action(BaseModel):
    description: str = Field(min_length=1, max_length=4000)
    owner_id: UUID | None = None
    due_date: date | None = None


class Track(BaseModel):
    status: Literal["todo", "in_progress", "blocked", "done", "implemented", "verified"]
    verification_evidence_id: UUID | None = None


def ensure_member(db, org, owner):
    if owner is not None and member(db, org, owner) is None:
        raise HTTPException(404, "Owner is not a member of this organisation")


@router.get("")
def list_options(scenario_id: UUID | None = None, asset_id: UUID | None = None,
                 page: int = Query(1, ge=1),
                 page_size: int = Query(50, ge=1, le=200), ctx: OrgContext = Depends(require_org()),
                 db: Session = Depends(get_db)):
    query = scoped(TreatmentOption, ctx.organisation_id)
    if scenario_id:
        query = query.filter_by(scenario_id=scenario_id)
    if asset_id:
        query = query.where(TreatmentOption.asset_ids.contains([str(asset_id)]))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(TreatmentOption.created_at.desc(), TreatmentOption.id)
                      .offset((page - 1) * page_size).limit(page_size))
    return {"items": [row_data(row) for row in rows], "total": total, "page": page, "page_size": page_size}


@router.post("/generate", status_code=202)
def generate(body: Generate | None = None, ctx: OrgContext = Depends(require_org("analyst")),
             db: Session = Depends(get_db)):
    scenario = None
    if body:
        scenario = db.scalar(scoped(RiskScenario, ctx.organisation_id).filter_by(id=body.scenario_id))
        if scenario is None:
            raise HTTPException(404, "Risk scenario not found")
    job = create_job(db, ctx.organisation_id, "treatment.generate", body.model_dump(mode="json") if body else {},
                     created_by=ctx.user.id, scope_id=scenario.scope_id if scenario else None)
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
    status = values.pop("status", None)
    justification = values.pop("justification", None)
    if status is not None:
        if values:
            raise HTTPException(422, "Save edits before changing treatment status")
        if status in {"approved", "rejected", "proposed"}:
            if ROLE_RANK[ctx.role] < ROLE_RANK["approver"]:
                raise HTTPException(403, "Requires role approver")
            if not justification:
                raise HTTPException(422, "An approval or review justification is required")
            return review(option_id, Decision(decision="requested" if status == "proposed" else status,
                                              comment=justification), ctx, db)
        if row.kind == "accept" or row.status not in {"approved", "in_progress", "implemented", "verified"}:
            raise HTTPException(409, "Approve an implementation option first")
        if status == "in_progress" and row.status in {"approved", "in_progress"}:
            row.status = status
        elif row.status != status:
            raise HTTPException(409, "Record completed and verified actions to update implementation status")
        db.commit()
        return row_data(row)
    if isinstance(values.get("owner_id"), str):
        raw_owner = values["owner_id"]
        try:
            values["owner_id"] = UUID(raw_owner)
        except ValueError:
            from app.models import OrganisationMembership
            values["owner_id"] = db.scalar(
                scoped(OrganisationMembership, org).join(User, User.id == OrganisationMembership.user_id)
                .where(User.email == raw_owner.strip().lower()).with_only_columns(User.id)
            )
            if values["owner_id"] is None:
                raise HTTPException(404, "Owner is not a member of this organisation")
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
    details["proposed_timeline"] = {"due_date": row.due_date.isoformat() if row.due_date else None,
                                    "duration_weeks": details.get("duration_weeks")}
    details["requested_inputs"] = [
        label for value, label in (
            (row.effort_expected, "Engineering effort"),
            (details.get("duration_weeks"), "Implementation duration"),
            (details.get("cost_expected"), "Implementation cost"),
            (details.get("expected_remaining_risk"), "Forecast residual risk with supporting evidence"),
            (row.due_date, "Approved maintenance date"),
        ) if value is None
    ]
    row.details = details
    db.commit()
    return row_data(row)


@router.post("/{option_id}/review")
def review(option_id: UUID, body: Decision, ctx: OrgContext = Depends(require_org("approver")),
           db: Session = Depends(get_db)):
    org = ctx.organisation_id
    row = get_option(db, org, option_id, lock=True)
    if row.status in {"in_progress", "implemented", "verified"}:
        raise HTTPException(409, "Implementation has started")
    if row.kind == "accept" and body.decision == "approved" and (
        not body.expires_on or body.expires_on <= date.today()
    ):
        raise HTTPException(422, "Risk acceptance requires a future expiry")
    if row.kind == "accept" and body.decision in {"approved", "rejected"}:
        risk = db.scalar(scoped(RiskAssessment, org).filter_by(
            scenario_id=row.scenario_id, is_current=True,
        ).order_by(RiskAssessment.created_at.desc(), RiskAssessment.id).limit(1))
        required = (risk.explanation or {}).get("acceptance_min_role") if risk else None
        if required not in ROLE_RANK or (risk and risk.escalation_rules_applied):
            required = "owner"
        if ROLE_RANK[ctx.role] < ROLE_RANK[required]:
            raise HTTPException(403, f"Risk acceptance treatment requires role {required}")
    expiry = datetime.combine(body.expires_on, time.max, tzinfo=UTC) if body.expires_on else None
    db.add(ApprovalRecord(organisation_id=org, target_id=row.id,
                          target_type="treatment",
                          decision=body.decision, decided_by=ctx.user.id, comment=body.comment, expires_at=expiry))
    row.status = "proposed" if body.decision == "requested" else body.decision
    if row.status == "approved" and row.kind != "accept" and db.scalar(
        scoped(TreatmentAction, org).filter_by(option_id=row.id).limit(1)
    ) is None:
        db.add(TreatmentAction(organisation_id=org, option_id=row.id, description=row.description,
                               owner_id=row.owner_id, due_date=row.due_date))
    db.commit()
    return row_data(row)


@router.get("/{option_id}/actions")
def list_actions(option_id: UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    org = ctx.organisation_id
    get_option(db, org, option_id)
    actions = list(db.scalars(scoped(TreatmentAction, org).filter_by(option_id=option_id)
                             .order_by(TreatmentAction.created_at, TreatmentAction.id)))
    return {"items": [row_data(action) for action in actions], "total": len(actions)}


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
    evidence_id = body.verification_evidence_id or action.verification_evidence_id
    if body.status == "verified" and evidence_id is None:
        raise HTTPException(422, "Verification evidence is required")
    if evidence_id and db.scalar(scoped(Evidence, org).filter_by(id=evidence_id).where(
        Evidence.verification_status != "rejected",
    )) is None:
        raise HTTPException(422, "Verification evidence is unavailable in this organisation")
    action.status = "implemented" if body.status == "done" else body.status
    action.verification_evidence_id = evidence_id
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


@router.post("/{option_id}/actions/{action_id}/evidence", status_code=201)
def upload_verification(option_id: UUID, action_id: UUID, file: UploadFile,
                        ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    from pathlib import PurePath

    org = ctx.organisation_id
    row = get_option(db, org, option_id, lock=True)
    if row.status not in {"approved", "in_progress", "implemented", "verified"}:
        raise HTTPException(409, "Approve the option before attaching implementation evidence")
    action = db.scalar(scoped(TreatmentAction, org).filter_by(id=action_id, option_id=option_id))
    if action is None:
        raise HTTPException(404, "Treatment action not found")
    limit = 10_000_000
    data = file.file.read(limit + 1)
    if not data or len(data) > limit:
        raise HTTPException(422 if not data else 413, "Evidence file must contain 1 byte to 10 MB")
    digest = hashlib.sha256(data).hexdigest()
    key = put_bytes("treatment-evidence", org, f"{action_id}/{digest}", data)
    evidence = record_evidence(
        db, organisation_id=org, collector="treatment", source_type="manual",
        source_identifier=f"treatment-action:{action.id}:{digest}",
        content={"uploaded_filename": PurePath(file.filename or "attachment").name[:255],
                 "sha256": digest, "size_bytes": len(data), "storage_key": key,
                 "uploaded_by": str(ctx.user.id)},
    )
    if action.verification_evidence_id != evidence.id:
        from app.models import EvidenceLink
        link = db.scalar(scoped(EvidenceLink, org).filter_by(
            target_id=action.id, target_type="treatment_action", evidence_id=evidence.id,
        ))
        if link is None:
            db.add(EvidenceLink(organisation_id=org, target_id=action.id, target_type="treatment_action",
                                evidence_id=evidence.id, relation="context"))
        action.verification_evidence_id = evidence.id
    db.commit()
    return row_data(action)

