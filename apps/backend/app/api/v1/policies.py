"""Policy frameworks, requirement hierarchy, append-only requirement assessments, evidence mapping, coverage.
This platform never certifies conformity and never submits anything to government."""
import hashlib
import json
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import OrgContext, require_org
from app.engines.policy import service as svc
from app.engines.policy.evidence_map import requirement_evidence_status
from app.engines.policy.loader import FrameworkFileError, ensure_seeded, load_document
from app.engines.risk_assessment.apiutil import audit, row
from app.models import (
    AssessmentScope, Evidence, EvidenceLink, PolicyFramework, PolicyRequirement, PolicyVersion, RequirementAssessment,
)

router = APIRouter()
DISCLAIMER = ("This platform is not government-approved or accredited and cannot certify compliance. "
              "'org_confirmed' is the organisation's own attestation, not verification by any regulator.")


def _visible_frameworks(ctx: OrgContext):
    return or_(~PolicyFramework.key.like("org:%"), PolicyFramework.key.like(f"org:{ctx.organisation_id}:%"))


def _fw_for_version(db: Session, ctx: OrgContext, version_id: uuid.UUID) -> PolicyVersion:
    v = db.scalar(select(PolicyVersion).join(PolicyFramework, PolicyFramework.id == PolicyVersion.framework_id).where(
        PolicyVersion.id == version_id, _visible_frameworks(ctx)))
    if not v:
        raise HTTPException(404, "Policy version not found")
    return v


def _req_for(db: Session, ctx: OrgContext, req_id: uuid.UUID) -> PolicyRequirement:
    r = db.scalar(select(PolicyRequirement).where(PolicyRequirement.id == req_id))
    if not r:
        raise HTTPException(404, "Requirement not found")
    _fw_for_version(db, ctx, r.policy_version_id)  # visibility check (org-imported frameworks are private to their org)
    return r


@router.get("/frameworks")
def frameworks(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    ensure_seeded(db)
    out = []
    for f in db.scalars(select(PolicyFramework).where(_visible_frameworks(ctx)).order_by(PolicyFramework.name)):
        vs = db.scalars(select(PolicyVersion).where(PolicyVersion.framework_id == f.id).order_by(PolicyVersion.created_at.desc()))
        out.append({**row(f), "origin": "organisation_import" if f.key.startswith("org:") else "official_pack", "disclaimer": DISCLAIMER,
                    "versions": [{**row(v), "source_urls": v.source_urls} for v in vs]})
    return out


def _tree(db, ctx, version_id: uuid.UUID, with_status: bool = True) -> list[dict]:
    reqs = list(db.scalars(select(PolicyRequirement).where(PolicyRequirement.policy_version_id == version_id).order_by(PolicyRequirement.requirement_key)))
    cur = {a.requirement_id: a for a in db.scalars(select(RequirementAssessment).where(
        RequirementAssessment.organisation_id == ctx.organisation_id, RequirementAssessment.is_current.is_(True), RequirementAssessment.scope_id.is_(None)))}
    nodes = {}
    for r in reqs:
        a = cur.get(r.id)
        items = requirement_evidence_status(db, ctx.organisation_id, r.id, r.required_evidence) if r.required_evidence else []
        nodes[r.id] = {**row(r), "status": a.status if a else "not_assessed", "owner_id": str(a.owner_id) if a and a.owner_id else None,
                       "status_updated_at": a.created_at if a else None,
                       "evidence_summary": {"required": len(items), "satisfied": sum(i["state"] == "satisfied" for i in items),
                                            "missing_or_partial": [i["key"] for i in items if i["state"] != "satisfied"]}, "children": []}
    roots = []
    for r in reqs:
        (nodes[r.parent_id]["children"] if r.parent_id in nodes else roots).append(nodes[r.id])
    return roots


@router.get("/versions/{version_id}/requirements")
def requirement_tree(version_id: uuid.UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    ensure_seeded(db)
    v = _fw_for_version(db, ctx, version_id)
    return {"version": {**row(v), "source_urls": v.source_urls}, "requirements": _tree(db, ctx, version_id), "disclaimer": DISCLAIMER}


@router.get("/requirements/{req_id}")
def requirement_detail(req_id: uuid.UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    r = _req_for(db, ctx, req_id)
    org = ctx.organisation_id
    hist = list(db.scalars(select(RequirementAssessment).where(RequirementAssessment.organisation_id == org,
                                                               RequirementAssessment.requirement_id == r.id).order_by(RequirementAssessment.created_at.desc())))
    items = requirement_evidence_status(db, org, r.id, r.required_evidence)
    links = db.execute(select(Evidence, EvidenceLink.relation).join(EvidenceLink, EvidenceLink.evidence_id == Evidence.id).where(
        EvidenceLink.organisation_id == org, EvidenceLink.target_type == "requirement", EvidenceLink.target_id == r.id)).all()
    cur = next((h for h in hist if h.is_current), None)
    return {**row(r), "status": cur.status if cur else "not_assessed", "review_history": [row(h) for h in hist],
            "required_evidence_status": items, "existing_evidence": [{"id": str(e.id), "relation": rel, "source_type": e.source_type,
                                                                     "verification_status": e.verification_status, "source_identifier": e.source_identifier} for e, rel in links],
            "missing_evidence": [i for i in items if i["state"] in ("missing", "partial", "attestation_required")],
            "allowed_next_statuses": sorted(svc.TRANSITIONS.get(cur.status if cur else "not_assessed", set())), "disclaimer": DISCLAIMER}


class StatusIn(BaseModel):
    status: str
    justification: str | None = None
    owner_id: uuid.UUID | None = None
    scope_id: uuid.UUID | None = None


@router.post("/requirements/{req_id}/assessments", status_code=201)
def set_requirement_status(req_id: uuid.UUID, body: StatusIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    """Append a status (history is never overwritten). org_confirmed / not_applicable need approver role + justification."""
    r = _req_for(db, ctx, req_id)
    if body.scope_id and not db.scalar(select(AssessmentScope.id).where(AssessmentScope.id == body.scope_id, AssessmentScope.organisation_id == ctx.organisation_id)):
        raise HTTPException(404, "Scope not found")
    try:
        ra = svc.set_status(db, ctx.organisation_id, r, body.status, actor=ctx.user.id, role=ctx.role, justification=body.justification,
                            owner_id=body.owner_id, scope_id=body.scope_id)
    except svc.TransitionError as e:
        raise HTTPException(409, str(e))
    db.commit()
    return {**row(ra), "disclaimer": DISCLAIMER}


@router.post("/assessments/refresh")
def refresh(version_id: uuid.UUID | None = None, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    """Re-derive evidence-collection statuses from platform activity (stocktake, plans, targets...). Never sets
    org_confirmed / not_applicable / pending_human_review."""
    ensure_seeded(db)
    res = svc.refresh_from_platform(db, ctx.organisation_id, version_id)
    audit(db, ctx, "policy.refresh", "organisation", ctx.organisation_id, {"changed": len(res["changed"])})
    db.commit()
    return res


@router.get("/coverage")
def coverage(version_id: uuid.UUID | None = None, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    ensure_seeded(db)
    if not version_id:
        v = db.scalar(select(PolicyVersion).join(PolicyFramework, PolicyFramework.id == PolicyVersion.framework_id).where(
            PolicyVersion.is_current.is_(True), PolicyFramework.key == "pspf-direction-002-2026"))
        if not v:
            raise HTTPException(404, "No policy version loaded")
        version_id = v.id
    else:
        _fw_for_version(db, ctx, version_id)
    return {"version_id": str(version_id), **svc.coverage(db, ctx.organisation_id, version_id)}


class RequirementIn(BaseModel):
    key: str = Field(min_length=1, max_length=96)
    parent_key: str | None = None
    obligation_type: str = Field(pattern="^(mandatory|recommendation|org_policy)$")
    text: str = Field(min_length=3)
    authoritative_source: str = Field(min_length=3, max_length=1024)
    deadline: date | None = None
    required_evidence: list[dict] = Field(default_factory=list)
    responsible_role: str | None = None


class GuidanceImport(BaseModel):
    framework_slug: str = Field(pattern="^[a-z0-9][a-z0-9\\-]{1,60}$")
    name: str = Field(min_length=3, max_length=512)
    authority: str = Field(min_length=2, max_length=255)
    version: str = Field(min_length=1, max_length=64)
    issued_on: date | None = None
    source_urls: list[str] = Field(min_length=1)
    attestation: str = Field(min_length=10, description="Importer's statement that the content is transcribed from the cited official source")
    requirements: list[RequirementIn] = Field(min_length=1, max_length=2000)


@router.post("/guidance-imports", status_code=201)
def import_guidance(body: GuidanceImport, ctx: OrgContext = Depends(require_org("admin")), db: Session = Depends(get_db)):
    """Authorised users may import additional official guidance (e.g. the Policy Explanatory Note) as an
    ORGANISATION-PRIVATE framework. The platform does not verify the content; it records the source and attestation."""
    doc = {"framework": {"key": f"org:{ctx.organisation_id}:{body.framework_slug}", "name": body.name, "jurisdiction": None,
                         "authority": f"{body.authority} (imported by organisation; not verified by the platform)"},
           "version": {"version": body.version, "issued_on": body.issued_on.isoformat() if body.issued_on else None,
                       "source_urls": body.source_urls, "verification_notes": [f"Imported by user {ctx.user.id}: {body.attestation}"]},
           "requirements": [{"key": r.key, "parent_key": r.parent_key, "obligation_type": r.obligation_type, "text": r.text,
                             "authoritative_source": r.authoritative_source, "deadline": r.deadline.isoformat() if r.deadline else None,
                             "required_evidence": [{**e, "origin": "importer-defined"} for e in r.required_evidence],
                             "responsible_role": r.responsible_role, "assessment_method": "human_attestation"} for r in body.requirements]}
    try:
        res = load_document(db, doc)
    except FrameworkFileError as e:
        raise HTTPException(422, str(e))
    audit(db, ctx, "policy.guidance_import", "organisation", ctx.organisation_id,
          {"framework": doc["framework"]["key"], "version": body.version, "sources": body.source_urls,
           "content_sha256": hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest(), **res})
    db.commit()
    return {"framework_key": doc["framework"]["key"], **res, "notice": "Imported content is organisation-private and unverified by the platform."}


class EvidenceLinkIn(BaseModel):
    evidence_id: uuid.UUID
    item_key: str | None = Field(default=None, max_length=23)


@router.post("/requirements/{req_id}/evidence", status_code=201)
def link_evidence(req_id: uuid.UUID, body: EvidenceLinkIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    r = _req_for(db, ctx, req_id)
    ev = db.scalar(select(Evidence).where(Evidence.id == body.evidence_id, Evidence.organisation_id == ctx.organisation_id))
    if not ev:
        raise HTTPException(404, "Evidence not found")
    if body.item_key and body.item_key not in {i["key"] for i in (r.required_evidence or [])}:
        raise HTTPException(422, "item_key is not a required-evidence item of this requirement")
    rel = f"supports:{body.item_key}" if body.item_key else "supports"
    if len(rel) > 32:
        raise HTTPException(422, "item_key too long")
    link = EvidenceLink(organisation_id=ctx.organisation_id, evidence_id=ev.id, target_type="requirement", target_id=r.id, relation=rel)
    db.add(link)
    audit(db, ctx, "policy.evidence_link", "requirement", r.id, {"evidence_id": str(ev.id), "relation": rel})
    db.commit()
    return row(link)
