"""Evidence explorer: search, detail, links, manual upload, verification workflow."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import Text, cast, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.evidence import record_evidence
from app.core.security import ROLE_RANK, OrgContext, require_org
from app.engines.risk_assessment.apiutil import audit, get_owned, paginate, row
from app.models import (
    Asset, BusinessCapability, BusinessProcess, ControlAssessment, Evidence, EvidenceLink, LegacyClassification,
    PolicyRequirement, RiskScenario, TreatmentOption, VulnerabilityFinding,
)

router = APIRouter()
TARGETS = {"asset": Asset, "risk": RiskScenario, "finding": VulnerabilityFinding, "classification": LegacyClassification,
           "treatment": TreatmentOption, "capability": BusinessCapability, "process": BusinessProcess,
           "control_assessment": ControlAssessment, "requirement": PolicyRequirement}
VERIF = {"unverified", "verified", "rejected", "stale"}


def _target_ok(db: Session, ctx: OrgContext, t: str, tid: uuid.UUID) -> bool:
    M = TARGETS.get(t)
    if not M:
        return False
    if t == "requirement":  # global table
        return db.scalar(select(M.id).where(M.id == tid)) is not None
    return db.scalar(select(M.id).where(M.id == tid, M.organisation_id == ctx.organisation_id)) is not None


def _summ(e: Evidence) -> dict:
    d = row(e, exclude={"content"})
    d["text_excerpt"] = (e.text_excerpt or "")[:400] or None
    return d


@router.get("")
def search(q: str | None = None, source_type: str | None = None, kind: str | None = None, verification_status: str | None = None,
           quality: str | None = None, target_type: str | None = None, target_id: uuid.UUID | None = None,
           collected_after: datetime | None = None, collected_before: datetime | None = None, page_no: int = Query(1, alias="page"),
           page_size: int = 50, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    st = select(Evidence).where(Evidence.organisation_id == ctx.organisation_id).order_by(Evidence.collected_at.desc(), Evidence.id)
    if q:
        like = f"%{q}%"
        st = st.where(or_(Evidence.text_excerpt.ilike(like), Evidence.source_identifier.ilike(like), Evidence.source_location.ilike(like),
                          Evidence.collector.ilike(like), cast(Evidence.reference_ids, Text).ilike(like)))
    for col, val in ((Evidence.source_type, source_type), (Evidence.kind, kind), (Evidence.verification_status, verification_status), (Evidence.quality, quality)):
        if val:
            st = st.where(col == val)
    if collected_after:
        st = st.where(Evidence.collected_at >= collected_after)
    if collected_before:
        st = st.where(Evidence.collected_at <= collected_before)
    if target_type or target_id:
        sub = select(EvidenceLink.evidence_id).where(EvidenceLink.organisation_id == ctx.organisation_id)
        if target_type:
            sub = sub.where(EvidenceLink.target_type == target_type)
        if target_id:
            sub = sub.where(EvidenceLink.target_id == target_id)
        st = st.where(Evidence.id.in_(sub))
    return paginate(db, st, page_no, page_size, lambda r: _summ(r[0]))


@router.get("/{evidence_id}")
def detail(evidence_id: uuid.UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    e = get_owned(db, Evidence, evidence_id, ctx, "Evidence")
    links = db.scalars(select(EvidenceLink).where(EvidenceLink.organisation_id == ctx.organisation_id, EvidenceLink.evidence_id == e.id))
    return {**row(e), "links": [row(l) for l in links],
            "note": "kind=inference/assertion records are not directly observed facts" if e.kind != "observation" else None}


class LinkIn(BaseModel):
    target_type: str
    target_id: uuid.UUID
    relation: str = Field(default="supports", pattern="^(supports|contradicts|context)$")


@router.post("/{evidence_id}/links", status_code=201)
def add_link(evidence_id: uuid.UUID, body: LinkIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    e = get_owned(db, Evidence, evidence_id, ctx, "Evidence")
    if body.target_type not in TARGETS or not _target_ok(db, ctx, body.target_type, body.target_id):
        raise HTTPException(422, f"Unknown target. Supported target_type: {sorted(TARGETS)}")
    dup = db.scalar(select(EvidenceLink.id).where(EvidenceLink.organisation_id == ctx.organisation_id, EvidenceLink.evidence_id == e.id,
                                                  EvidenceLink.target_type == body.target_type, EvidenceLink.target_id == body.target_id,
                                                  EvidenceLink.relation == body.relation))
    if dup:
        raise HTTPException(409, "Link already exists")
    l = EvidenceLink(organisation_id=ctx.organisation_id, evidence_id=e.id, **body.model_dump())
    db.add(l)
    audit(db, ctx, "evidence.link", "evidence", e.id, body.model_dump(mode="json"))
    db.commit()
    return row(l)


@router.delete("/{evidence_id}/links/{link_id}", status_code=204)
def remove_link(evidence_id: uuid.UUID, link_id: uuid.UUID, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    l = db.scalar(select(EvidenceLink).where(EvidenceLink.id == link_id, EvidenceLink.evidence_id == evidence_id,
                                             EvidenceLink.organisation_id == ctx.organisation_id))
    if not l:
        raise HTTPException(404, "Link not found")
    audit(db, ctx, "evidence.unlink", "evidence", evidence_id, {"link": str(link_id)})
    db.delete(l)
    db.commit()


@router.post("/manual", status_code=201)
async def upload_manual(title: str = Form(...), description: str | None = Form(default=None), target_type: str | None = Form(default=None),
                        target_id: uuid.UUID | None = Form(default=None), relation: str = Form(default="supports"),
                        quality: str = Form(default="unknown"), file: UploadFile | None = File(default=None),
                        ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    """Manually supplied evidence (statement and/or file). Recorded as kind='assertion', unverified until a reviewer verifies it."""
    if not description and not file:
        raise HTTPException(422, "Provide a description and/or a file")
    if quality not in ("high", "medium", "low", "unknown"):
        raise HTTPException(422, "Invalid quality")
    if target_type and (target_type not in TARGETS or not target_id or not _target_ok(db, ctx, target_type, target_id)):
        raise HTTPException(422, "Invalid link target")
    content: dict = {"title": title}
    text = description
    loc = None
    if file:
        data = await file.read()
        if len(data) > get_settings().max_upload_mb * 1024 * 1024:
            raise HTTPException(413, "File too large")
        import hashlib
        from pathlib import Path
        h = hashlib.sha256(data).hexdigest()
        ext = Path(file.filename or "").suffix.lower()[:10]
        key = f"{ctx.organisation_id}/manual_evidence/{h}{ext}"
        p = Path(get_settings().storage_root) / key
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        content.update({"filename": file.filename, "size": len(data), "sha256": h, "storage_key": key})
        loc = key
        if ext in (".txt", ".md", ".csv") and not text:
            text = data[:20000].decode("utf-8", errors="replace")
    ev = record_evidence(db, organisation_id=ctx.organisation_id, source_type="manual", kind="assertion",
                         source_identifier=f"manual:{ctx.user.id}:{title[:200]}", source_location=loc, collector=f"user:{ctx.user.id}",
                         content=content, text_excerpt=text, quality=quality,
                         link_to=[(target_type, target_id, relation)] if target_type else None)
    audit(db, ctx, "evidence.manual_upload", "evidence", ev.id, {"title": title})
    db.commit()
    return _summ(ev)


class VerifyIn(BaseModel):
    verification_status: str
    note: str | None = None
    quality: str | None = None


@router.patch("/{evidence_id}/verification")
def verify(evidence_id: uuid.UUID, body: VerifyIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    """Analysts can mark unverified/stale; verifying or rejecting needs approver. A note is required for verified/rejected."""
    e = get_owned(db, Evidence, evidence_id, ctx, "Evidence")
    if body.verification_status not in VERIF:
        raise HTTPException(422, f"verification_status must be one of {sorted(VERIF)}")
    if body.verification_status in ("verified", "rejected"):
        if ROLE_RANK[ctx.role] < ROLE_RANK["approver"]:
            raise HTTPException(403, "Verifying or rejecting evidence requires the approver role")
        if not (body.note and body.note.strip()):
            raise HTTPException(422, "A note explaining the verification decision is required")
    if body.quality and body.quality not in ("high", "medium", "low", "unknown"):
        raise HTTPException(422, "Invalid quality")
    before = {"verification_status": e.verification_status, "quality": e.quality}
    e.verification_status = body.verification_status
    if body.quality:
        e.quality = body.quality
    audit(db, ctx, "evidence.verification", "evidence", e.id, {"before": before, "after": body.model_dump(), "at": datetime.now(UTC).isoformat()})
    db.commit()
    return _summ(e)
