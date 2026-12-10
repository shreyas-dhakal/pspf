"""Risk register: scenarios + append-only deterministic assessments. See app.engines.risk_assessment."""
import csv
import io
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, literal_column, or_, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import ROLE_RANK, OrgContext, require_org
from app.engines.risk_assessment.apiutil import audit, get_owned, paginate, row
from app.engines.risk_assessment.config import load_config
from app.engines.risk_assessment.service import AUTO_PREFIX, assess_scenario, current_findings
from app.jobs.celery_app import create_job, enqueue
from app.models import (
    ApprovalRecord, Asset, BusinessCapability, BusinessOwner, Evidence, EvidenceLink, RiskAssessment, RiskScenario,
    TreatmentOption, VulnerabilityFinding,
)

router = APIRouter()
REVIEW = {"unreviewed", "confirmed", "rejected", "needs_information"}


def _view(s: RiskScenario, a: RiskAssessment | None, n_ev: int = 0) -> dict:
    return {**row(s), "assessment": None if not a else {
        "id": str(a.id), "likelihood": a.likelihood, "impact": a.impact, "inherent_rating": a.inherent_rating,
        "residual_likelihood": a.residual_likelihood, "residual_impact": a.residual_impact,
        "residual_rating": a.residual_rating, "evidence_quality": a.evidence_quality,
        "uncertainty_count": len(a.uncertainties or []), "escalated": bool(a.escalation_rules_applied),
        "mandatory_treatment": (a.explanation or {}).get("mandatory_treatment"),
        "exceeds_appetite": (a.explanation or {}).get("exceeds_appetite"), "matrix_config_version": a.matrix_config_version,
        "assessed_at": (a.explanation or {}).get("assessed_at")}, "evidence_count": n_ev}


def _filtered(ctx: OrgContext, rating, residual_rating, status, review_status, owner_id, asset_id, q, escalated,
              has_uncertainty, exceeds_appetite, mandatory, scope_id, sort, desc):
    A = RiskAssessment
    st = select(RiskScenario, A).outerjoin(A, (A.scenario_id == RiskScenario.id) & (A.is_current.is_(True))).where(
        RiskScenario.organisation_id == ctx.organisation_id)
    if rating:
        st = st.where(A.inherent_rating.in_(rating.split(",")))
    if residual_rating:
        st = st.where(A.residual_rating.in_(residual_rating.split(",")))
    if status:
        st = st.where(RiskScenario.status == status)
    if review_status:
        st = st.where(RiskScenario.review_status == review_status)
    if owner_id:
        st = st.where(RiskScenario.owner_id == owner_id)
    if asset_id:
        st = st.where(RiskScenario.affected_asset_ids.contains([str(asset_id)]))
    if scope_id:
        st = st.where(RiskScenario.scope_id == scope_id)
    if q:
        st = st.where(or_(RiskScenario.title.ilike(f"%{q}%"), RiskScenario.threat_event.ilike(f"%{q}%"),
                          RiskScenario.weakness.ilike(f"%{q}%"), RiskScenario.consequences.ilike(f"%{q}%")))
    if escalated is not None:
        st = st.where(A.escalation_rules_applied.is_not(None) if escalated else A.escalation_rules_applied.is_(None))
    if has_uncertainty is not None:
        st = st.where((func.jsonb_array_length(func.coalesce(A.uncertainties, literal_column("'[]'::jsonb"))) > 0) == has_uncertainty)
    if exceeds_appetite is not None:
        st = st.where(A.explanation["exceeds_appetite"].astext == ("true" if exceeds_appetite else "false"))
    if mandatory is not None:
        st = st.where(A.explanation["mandatory_treatment"].astext == ("true" if mandatory else "false"))
    score = func.coalesce(A.residual_likelihood * A.residual_impact, -1)
    cols = {"residual_score": score, "inherent_score": func.coalesce(A.likelihood * A.impact, -1),
            "title": RiskScenario.title, "created_at": RiskScenario.created_at, "updated_at": RiskScenario.updated_at,
            "status": RiskScenario.status, "review_status": RiskScenario.review_status}
    if sort not in cols:
        raise HTTPException(422, f"sort must be one of {sorted(cols)}")
    return st.order_by(cols[sort].desc() if desc else cols[sort].asc(), RiskScenario.id)


@router.get("")
def list_risks(rating: str | None = None, residual_rating: str | None = None, status: str | None = None,
               review_status: str | None = None, owner_id: uuid.UUID | None = None, asset_id: uuid.UUID | None = None,
               scope_id: uuid.UUID | None = None, q: str | None = None, escalated: bool | None = None,
               has_uncertainty: bool | None = None, exceeds_appetite: bool | None = None, mandatory_treatment: bool | None = None,
               sort: str = "residual_score", desc: bool = True, page_no: int = Query(1, alias="page"), page_size: int = 50,
               ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    st = _filtered(ctx, rating, residual_rating, status, review_status, owner_id, asset_id, q, escalated, has_uncertainty,
                   exceeds_appetite, mandatory_treatment, scope_id, sort, desc)
    res = paginate(db, st, page_no, page_size, lambda r: _view(r[0], r[1]))
    ids = [uuid.UUID(i["id"]) for i in res["items"]]
    if ids:
        cnt = dict(db.execute(select(EvidenceLink.target_id, func.count()).where(
            EvidenceLink.organisation_id == ctx.organisation_id, EvidenceLink.target_type == "risk",
            EvidenceLink.target_id.in_(ids)).group_by(EvidenceLink.target_id)).all())
        for i in res["items"]:
            i["evidence_count"] = cnt.get(uuid.UUID(i["id"]), 0)
    return res


@router.get("/export.csv")
def export_csv(rating: str | None = None, residual_rating: str | None = None, status: str | None = None,
               review_status: str | None = None, owner_id: uuid.UUID | None = None, asset_id: uuid.UUID | None = None,
               q: str | None = None, sort: str = "residual_score", desc: bool = True,
               ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    st = _filtered(ctx, rating, residual_rating, status, review_status, owner_id, asset_id, q, None, None, None, None, None, sort, desc)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "title", "status", "review_status", "owner_id", "likelihood", "impact", "inherent_rating", "residual_rating",
                "evidence_quality", "uncertainties", "escalated", "mandatory_treatment", "matrix_version", "threat_event", "weakness", "consequences"])
    for s, a in db.execute(st).all():
        def safe(v):  # neutralise spreadsheet formula injection
            v = "" if v is None else str(v)
            return "'" + v if v[:1] in "=+-@\t\r" else v
        w.writerow([s.id, safe(s.title), s.status, s.review_status, s.owner_id or "", a and a.likelihood or "", a and a.impact or "",
                    a and a.inherent_rating or "", a and a.residual_rating or "", a and a.evidence_quality or "",
                    len(a.uncertainties or []) if a else "", bool(a and a.escalation_rules_applied),
                    (a.explanation or {}).get("mandatory_treatment") if a else "", a and a.matrix_config_version or "",
                    safe(s.threat_event), safe(s.weakness), safe(s.consequences)])
    audit(db, ctx, "risk.export", "organisation", ctx.organisation_id, {"format": "csv"})
    db.commit()
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="risk-register.csv"'})


@router.get("/matrix")
def matrix(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    cfg = load_config(db, ctx.organisation_id)
    cells = db.execute(select(RiskAssessment.residual_likelihood, RiskAssessment.residual_impact, func.count()).where(
        RiskAssessment.organisation_id == ctx.organisation_id, RiskAssessment.is_current.is_(True),
        RiskAssessment.residual_likelihood.is_not(None), RiskAssessment.residual_impact.is_not(None)).group_by(
        RiskAssessment.residual_likelihood, RiskAssessment.residual_impact)).all()
    undetermined = db.scalar(select(func.count()).select_from(RiskAssessment).where(
        RiskAssessment.organisation_id == ctx.organisation_id, RiskAssessment.is_current.is_(True), RiskAssessment.impact.is_(None)))
    return {"config": cfg.model_dump(mode="json"), "version_label": cfg.version_label(),
            "ratings": [{"likelihood": l, "impact": i, "score": l * i, "rating": cfg.rating_for(l * i)} for l in range(1, 6) for i in range(1, 6)],
            "residual_distribution": [{"likelihood": l, "impact": i, "count": c} for l, i, c in cells],
            "undetermined_impact": undetermined,
            "note": "Edit via PUT /api/v1/settings/risk (admin)."}


class ScenarioIn(BaseModel):
    title: str = Field(min_length=3, max_length=512)
    threat_event: str = Field(min_length=3)
    weakness: str | None = None
    consequences: str | None = None
    affected_asset_ids: list[uuid.UUID] = Field(min_length=1)
    owner_id: uuid.UUID | None = None
    control_ids: list[uuid.UUID] | None = None
    capability_ids: list[uuid.UUID] | None = None


@router.post("", status_code=201)
def create_scenario(body: ScenarioIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    if body.title.startswith(AUTO_PREFIX):
        raise HTTPException(422, "That title prefix is reserved for system-generated scenarios")
    n = db.scalar(select(func.count()).select_from(Asset).where(Asset.organisation_id == ctx.organisation_id, Asset.id.in_(body.affected_asset_ids)))
    if n != len(set(body.affected_asset_ids)):
        raise HTTPException(422, "One or more assets do not exist in this organisation")
    if body.owner_id:
        get_owned(db, BusinessOwner, body.owner_id, ctx, "Owner")
    s = RiskScenario(organisation_id=ctx.organisation_id, title=body.title, threat_event=body.threat_event, weakness=body.weakness,
                     consequences=body.consequences, affected_asset_ids=[str(i) for i in body.affected_asset_ids], owner_id=body.owner_id,
                     control_ids=[str(i) for i in body.control_ids] if body.control_ids else None,
                     capability_ids=[str(i) for i in body.capability_ids] if body.capability_ids else None,
                     review_status="confirmed")
    db.add(s)
    db.flush()
    a, _ = assess_scenario(db, ctx.organisation_id, s, load_config(db, ctx.organisation_id), reason="manual scenario created")
    audit(db, ctx, "risk.scenario_create", "risk", s.id)
    db.commit()
    return _view(s, a)


class RecalcIn(BaseModel):
    scenario_ids: list[uuid.UUID] = Field(default_factory=list)
    asset_ids: list[uuid.UUID] = Field(default_factory=list)
    force: bool = False


@router.post("/recalculate", status_code=202)
def recalc_job(body: RecalcIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    """Generate/refresh scenarios and (re)assess. Runs as a job; assessments are append-only."""
    job = create_job(db, ctx.organisation_id, "risk.recalculate", {
        "scenario_ids": [str(i) for i in body.scenario_ids], "asset_ids": [str(i) for i in body.asset_ids],
        "force": body.force, "reason": f"manual recalculation by user {ctx.user.id}"}, created_by=ctx.user.id)
    enqueue(job)
    return {"job_id": str(job.id)}


class BulkIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=1000)
    review_status: str
    note: str | None = None


@router.post("/bulk-review")
def bulk_review(body: BulkIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    if body.review_status not in REVIEW:
        raise HTTPException(422, f"review_status must be one of {sorted(REVIEW)}")
    rows = list(db.scalars(select(RiskScenario).where(RiskScenario.organisation_id == ctx.organisation_id, RiskScenario.id.in_(body.ids))))
    for s in rows:
        s.review_status = body.review_status
    audit(db, ctx, "risk.bulk_review", "risk", None, {"ids": [str(s.id) for s in rows], "review_status": body.review_status, "note": body.note})
    db.commit()
    return {"updated": len(rows), "not_found": len(body.ids) - len(rows)}


@router.get("/{risk_id}")
def get_risk(risk_id: uuid.UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    s = get_owned(db, RiskScenario, risk_id, ctx, "Risk")
    org = ctx.organisation_id
    cur = db.scalar(select(RiskAssessment).where(RiskAssessment.organisation_id == org, RiskAssessment.scenario_id == s.id,
                                                 RiskAssessment.is_current.is_(True)))
    hist = db.scalars(select(RiskAssessment).where(RiskAssessment.organisation_id == org, RiskAssessment.scenario_id == s.id).order_by(RiskAssessment.created_at.desc()))
    aid = [uuid.UUID(i) for i in (s.affected_asset_ids or [])]
    assets = db.scalars(select(Asset).where(Asset.organisation_id == org, Asset.id.in_(aid))) if aid else []
    fids = [uuid.UUID(i) for i in (s.finding_ids or [])]
    findings = [{"id": str(f.id), "asset_id": str(f.asset_id), "status": f.status, "match_confidence": f.match_confidence}
                for f in db.scalars(select(VulnerabilityFinding).where(VulnerabilityFinding.organisation_id == org, VulnerabilityFinding.id.in_(fids)))] if fids else []
    caps = db.scalars(select(BusinessCapability).where(BusinessCapability.organisation_id == org,
                                                       BusinessCapability.id.in_([uuid.UUID(i) for i in (s.capability_ids or [])]))) if s.capability_ids else []
    treatments = db.scalars(select(TreatmentOption).where(TreatmentOption.organisation_id == org, TreatmentOption.scenario_id == s.id))
    evs = db.scalars(select(Evidence).join(EvidenceLink, EvidenceLink.evidence_id == Evidence.id).where(
        EvidenceLink.organisation_id == org, EvidenceLink.target_type == "risk", EvidenceLink.target_id == s.id).limit(100))
    acc = db.scalars(select(ApprovalRecord).where(ApprovalRecord.organisation_id == org, ApprovalRecord.target_type == "risk_acceptance",
                                                  ApprovalRecord.target_id == s.id).order_by(ApprovalRecord.created_at.desc()))
    return {**_view(s, cur),
            "current_assessment": row(cur) if cur else None,
            "history": [{"id": str(h.id), "is_current": h.is_current, "inherent_rating": h.inherent_rating, "residual_rating": h.residual_rating,
                         "likelihood": h.likelihood, "impact": h.impact, "created_at": h.created_at, "matrix_config_version": h.matrix_config_version,
                         "reason": (h.explanation or {}).get("reason")} for h in hist],
            "assets": [{"id": str(a.id), "name": a.name, "asset_type": a.asset_type, "version": a.version, "external_exposure": a.external_exposure} for a in assets],
            "findings": findings, "capabilities": [row(c) for c in caps],
            "recommended_treatments": [{"id": str(t.id), "kind": t.kind, "status": t.status, "description": t.description, "generated_by": t.generated_by} for t in treatments],
            "evidence": [{"id": str(e.id), "kind": e.kind, "source_type": e.source_type, "quality": e.quality, "verification_status": e.verification_status,
                          "source_identifier": e.source_identifier} for e in evs],
            "acceptance_history": [row(a) for a in acc],
            "disclaimer": "Ratings come from a deterministic matrix, not an AI score. Treatments are advisory only."}


class ScenarioPatch(BaseModel):
    owner_id: uuid.UUID | None = None
    review_status: str | None = None
    status: str | None = None
    consequences: str | None = None
    weakness: str | None = None
    control_ids: list[uuid.UUID] | None = None


@router.patch("/{risk_id}")
def patch_risk(risk_id: uuid.UUID, body: ScenarioPatch, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    s = get_owned(db, RiskScenario, risk_id, ctx, "Risk")
    d = body.model_dump(exclude_unset=True)
    if "review_status" in d and d["review_status"] not in REVIEW:
        raise HTTPException(422, f"review_status must be one of {sorted(REVIEW)}")
    if "status" in d and d["status"] not in ("open", "closed", "no_longer_applicable"):
        raise HTTPException(422, "status must be open|closed|no_longer_applicable (use /acceptance to accept a risk)")
    if d.get("owner_id"):
        get_owned(db, BusinessOwner, d["owner_id"], ctx, "Owner")
    if "control_ids" in d:
        d["control_ids"] = [str(i) for i in d["control_ids"] or []] or None
    for k, v in d.items():
        setattr(s, k, v)
    audit(db, ctx, "risk.update", "risk", s.id, {k: str(v) for k, v in d.items()})
    if "control_ids" in d or "owner_id" in d:
        assess_scenario(db, ctx.organisation_id, s, load_config(db, ctx.organisation_id), reason="scenario edited")
    db.commit()
    return _view(s, db.scalar(select(RiskAssessment).where(RiskAssessment.scenario_id == s.id, RiskAssessment.is_current.is_(True))))


@router.post("/{risk_id}/recalculate")
def recalc_one(risk_id: uuid.UUID, force: bool = False, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    s = get_owned(db, RiskScenario, risk_id, ctx, "Risk")
    a, changed = assess_scenario(db, ctx.organisation_id, s, load_config(db, ctx.organisation_id), reason="manual recalculation", force=force)
    audit(db, ctx, "risk.recalculate", "risk", s.id, {"changed": changed})
    db.commit()
    return {"changed": changed, **_view(s, a)}


class AcceptIn(BaseModel):
    decision: str
    comment: str | None = None
    expires_at: datetime | None = None


@router.post("/{risk_id}/acceptance")
def acceptance(risk_id: uuid.UUID, body: AcceptIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    """requested|approved|rejected. Approval needs the role configured as acceptance authority for the risk's residual rating,
    a comment, and an expiry (acceptances always lapse and are re-reviewed by monitoring)."""
    s = get_owned(db, RiskScenario, risk_id, ctx, "Risk")
    if body.decision not in ("requested", "approved", "rejected"):
        raise HTTPException(422, "decision must be requested|approved|rejected")
    cur = db.scalar(select(RiskAssessment).where(RiskAssessment.scenario_id == s.id, RiskAssessment.is_current.is_(True)))
    if body.decision in ("approved", "rejected"):
        cfg = load_config(db, ctx.organisation_id)
        need = cfg.acceptance_authority.get(cur.residual_rating if cur else "", "owner") if cur and cur.residual_rating != "undetermined" else "owner"
        if ROLE_RANK[ctx.role] < ROLE_RANK[need]:
            raise HTTPException(403, f"Accepting/rejecting a '{cur.residual_rating if cur else 'unassessed'}' risk requires role '{need}'")
        if not (body.comment and body.comment.strip()):
            raise HTTPException(422, "A justification comment is required")
    if body.decision == "approved":
        if not body.expires_at or body.expires_at <= datetime.now(body.expires_at.tzinfo):
            raise HTTPException(422, "An approved acceptance needs a future expires_at")
        if cur and (cur.explanation or {}).get("escalation_rules_applied") or (cur and cur.escalation_rules_applied):
            if ROLE_RANK[ctx.role] < ROLE_RANK["owner"]:
                raise HTTPException(403, "Escalated risks can only be accepted by an owner")
        s.status = "accepted"
    rec = ApprovalRecord(organisation_id=ctx.organisation_id, target_type="risk_acceptance", target_id=s.id, decision=body.decision,
                         decided_by=ctx.user.id, comment=body.comment, expires_at=body.expires_at)
    db.add(rec)
    audit(db, ctx, f"risk.acceptance.{body.decision}", "risk", s.id, {"expires_at": str(body.expires_at), "comment": body.comment})
    db.commit()
    return row(rec)
