from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.v1.roadmaps import page_response, require_scope
from app.api.v1.treatments import row_data
from app.core.db import get_db
from app.core.evidence import validate_evidence_refs
from app.core.security import OrgContext, require_org
from app.core.storage import storage_path
from app.engines.dependency_graph.service import scoped
from app.engines.optimisation.baseline import within
from app.engines.reporting.service import TITLES
from app.jobs.celery_app import create_job, enqueue
from app.models import ApprovalRecord, Organisation, PolicyVersion, Report

router = APIRouter()
FORMATS = {"pdf": "application/pdf", "csv": "text/csv", "json": "application/json"}


class Generate(BaseModel):
    report_type: str
    scope_id: UUID | None = None
    policy_version_id: UUID | None = None
    title: str | None = Field(default=None, min_length=1, max_length=512)


class Section(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    narrative: str | None = Field(default=None, max_length=50000)
    rows: list[dict[str, Any]] = Field(default_factory=list, max_length=20000)


class Revise(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=512)
    sections: list[Section] | None = Field(default=None, min_length=1, max_length=100)
    assumptions_and_unknowns: dict[str, Any] | None = None
    supplementary_evidence_ids: list[str] = Field(default_factory=list, max_length=100)
    change_summary: str = Field(min_length=1, max_length=4000)


class Decision(BaseModel):
    comment: str = Field(min_length=1, max_length=4000)


def get_report(db, org, report_id, lock=False):
    query = scoped(Report, org).filter_by(id=report_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, "Report version not found")
    return row


def family_query(row):
    family = (row.content or {}).get("family_id", str(row.id))
    return scoped(Report, row.organisation_id).where(or_(
        Report.content["family_id"].as_string() == family, Report.id == UUID(family),
    ))


@router.get("")
def list_reports(scope_id: UUID | None = None, report_type: str | None = None,
                 page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                 ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    query = within(scoped(Report, ctx.organisation_id), Report, scope_id)
    if report_type:
        query = query.filter_by(report_type=report_type)
    return page_response(db, query, Report, page, page_size)


@router.get("/types")
def report_types(ctx: OrgContext = Depends(require_org())):
    return {"items": [{"report_type": key, "title": title} for key, title in TITLES.items()]}


@router.post("/generate", status_code=202)
def generate(body: Generate, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    require_scope(db, ctx.organisation_id, body.scope_id)
    if body.report_type not in TITLES:
        raise HTTPException(422, "Unsupported report type")
    if body.policy_version_id is not None and db.get(PolicyVersion, body.policy_version_id) is None:
        raise HTTPException(404, "Policy version not found")
    job = create_job(db, ctx.organisation_id, "report.generate", body.model_dump(mode="json"),
                     created_by=ctx.user.id, scope_id=body.scope_id)
    enqueue(job)
    return {"job_id": str(job.id)}


@router.get("/{report_id}")
def detail(report_id: UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    org = ctx.organisation_id
    row = get_report(db, org, report_id)
    approvals = db.scalars(scoped(ApprovalRecord, org).where(
        ApprovalRecord.target_id == report_id, ApprovalRecord.target_type.in_(["report", "plan"]),
    ).order_by(ApprovalRecord.created_at, ApprovalRecord.id))
    return {**row_data(row), "approvals": [row_data(approval) for approval in approvals]}


@router.get("/{report_id}/versions")
def versions(report_id: UUID, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
             ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    return page_response(db, family_query(get_report(db, ctx.organisation_id, report_id)), Report, page, page_size)


@router.patch("/{report_id}", status_code=201)
def revise(report_id: UUID, body: Revise, ctx: OrgContext = Depends(require_org("analyst")),
           db: Session = Depends(get_db)):
    org = ctx.organisation_id
    if len(body.model_dump_json().encode()) > 8_000_000:
        raise HTTPException(413, "Report revision exceeds 8 MB")
    db.scalar(select(Organisation).where(Organisation.id == org).with_for_update())
    row = get_report(db, org, report_id, lock=True)
    latest = db.scalar(family_query(row).order_by(Report.version.desc(), Report.id).limit(1))
    if latest.id != row.id:
        raise HTTPException(409, "Revise the latest version of this report")
    try:
        checked = validate_evidence_refs(db, org, body.supplementary_evidence_ids)
        if body.sections:
            referenced = []
            pending = [s.model_dump() for s in body.sections]
            while pending:
                value = pending.pop()
                if isinstance(value, list):
                    pending.extend(value)
                if isinstance(value, dict):
                    for key, nested in value.items():
                        if key in {"evidence_ids", "estimate_evidence_ids", "review_evidence_ids"}:
                            if nested is not None and not (
                                isinstance(nested, list) and all(isinstance(ref, str) for ref in nested)
                            ):
                                raise ValueError("Evidence references must be arrays of IDs")
                            referenced.extend(nested or [])
                        elif isinstance(nested, (dict, list)):
                            pending.append(nested)
            checked += validate_evidence_refs(db, org, referenced)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    original = row.content or {}
    if not original.get("header") or not original.get("sections"):
        raise HTTPException(409, "This report version lacks editable structured content")
    header = {**original["header"], "approval_status": "draft", "document_version": row.version + 1,
              "last_revised_at": datetime.now(UTC).isoformat(),
              "evidence_references": sorted(set(original["header"].get("evidence_references", []))
                                            | set(map(str, checked)))}
    if body.assumptions_and_unknowns is not None:
        header["assumptions_and_unknowns"] = body.assumptions_and_unknowns
    title = body.title or row.title
    new = Report(
        organisation_id=org, scope_id=row.scope_id, report_type=row.report_type, title=title,
        version=row.version + 1, generated_at=row.generated_at, policy_version_id=row.policy_version_id,
        data_freshness=row.data_freshness, status="draft",
        content={
            "title": title, "family_id": original.get("family_id", str(row.id)), "parent_version_id": str(row.id),
            "change_summary": body.change_summary, "header": header,
            "sections": [section.model_dump() for section in body.sections] if body.sections else original["sections"],
        },
    )
    db.add(new)
    db.commit()
    return row_data(new)


def decide(db, ctx, report_id, body, decision):
    org = ctx.organisation_id
    row = get_report(db, org, report_id, lock=True)
    if decision == "requested" and row.status != "draft":
        raise HTTPException(409, "Only a draft can be submitted for review")
    if decision != "requested" and row.status != "in_review":
        raise HTTPException(409, "Submit this version for review before deciding")
    status = {"requested": "in_review", "approved": "approved", "rejected": "draft"}[decision]
    target_type = "plan" if row.report_type == "risk_management_plan" else "report"
    approval = ApprovalRecord(organisation_id=org, target_type=target_type, target_id=row.id,
                              decision=decision, decided_by=ctx.user.id, comment=body.comment)
    db.add(approval)
    db.flush()
    current = row.content or {}
    audit = {**row_data(approval), "report_version": row.version}
    sections = [dict(s) for s in current["sections"]]
    for index, section in enumerate(sections):
        if section["title"] == "Approval records":
            sections[index] = {**section, "rows": [*section.get("rows", []), audit]}
            break
    else:
        sections.append({"title": "Approval records", "rows": [audit]})
    row.content = {**current, "header": {**current["header"], "approval_status": decision},
                   "sections": sections}
    row.status = status
    db.commit()
    return row_data(row)


@router.post("/{report_id}/submit")
@router.post("/{report_id}/request-review")
def submit(report_id: UUID, body: Decision, ctx: OrgContext = Depends(require_org("analyst")),
           db: Session = Depends(get_db)):
    return decide(db, ctx, report_id, body, "requested")


@router.post("/{report_id}/approve")
def approve(report_id: UUID, body: Decision, ctx: OrgContext = Depends(require_org("approver")),
            db: Session = Depends(get_db)):
    approved = decide(db, ctx, report_id, body, "approved")
    return {**approved, "export_job_id": export(report_id, ctx, db)["job_id"]}


@router.post("/{report_id}/reject")
def reject(report_id: UUID, body: Decision, ctx: OrgContext = Depends(require_org("approver")),
           db: Session = Depends(get_db)):
    return decide(db, ctx, report_id, body, "rejected")


@router.post("/{report_id}/export", status_code=202)
def export(report_id: UUID, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    org = ctx.organisation_id
    row = get_report(db, org, report_id)
    if row.status not in {"approved", "exported"}:
        raise HTTPException(409, "Approve this report version before export")
    job = create_job(db, org, "report.export", {"report_id": str(row.id)},
                     created_by=ctx.user.id, scope_id=row.scope_id)
    enqueue(job)
    return {"job_id": str(job.id)}


@router.get("/{report_id}/download")
@router.get("/{report_id}/download/{format}")
def download(report_id: UUID, format: Literal["pdf", "csv", "json"], ctx: OrgContext = Depends(require_org()),
             db: Session = Depends(get_db)):
    org = ctx.organisation_id
    row = get_report(db, org, report_id)
    key = (row.storage_keys or {}).get(format)
    if row.status != "exported" or not key:
        raise HTTPException(409, "This report version has no completed export")
    path = storage_path("reports", org, key)
    if not path.is_file():
        raise HTTPException(404, "Report export file not found")
    return FileResponse(path, filename=f"{row.report_type}-v{row.version}.{format}", media_type=FORMATS[format])

