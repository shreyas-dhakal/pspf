"""Security control records and control assessments. Controls reduce residual risk ONLY when effectiveness is evidenced:
`effectiveness_evidenced=true` requires evidence ids that exist in this organisation (validated), which are then linked."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.evidence import validate_evidence_refs
from app.core.security import OrgContext, require_org
from app.engines.risk_assessment.apiutil import audit, get_owned, paginate, row
from app.models import Asset, ControlAssessment, EvidenceLink, SecurityControl

router = APIRouter()
EFFECT = {"effective", "partial", "ineffective", "unknown"}


class ControlIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    catalogue: str | None = Field(default=None, max_length=64)
    control_ref: str | None = Field(default=None, max_length=64)
    description: str | None = None


@router.get("")
def list_controls(q: str | None = None, catalogue: str | None = None, page_no: int = Query(1, alias="page"), page_size: int = 50,
                  ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    st = select(SecurityControl).where(SecurityControl.organisation_id == ctx.organisation_id).order_by(SecurityControl.name)
    if q:
        st = st.where(SecurityControl.name.ilike(f"%{q}%") | SecurityControl.control_ref.ilike(f"%{q}%"))
    if catalogue:
        st = st.where(SecurityControl.catalogue == catalogue)
    return paginate(db, st, page_no, page_size, lambda r: row(r[0]))


@router.post("", status_code=201)
def create_control(body: ControlIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    c = SecurityControl(organisation_id=ctx.organisation_id, **body.model_dump())
    db.add(c)
    db.flush()
    audit(db, ctx, "control.create", "control", c.id, {"name": c.name})
    db.commit()
    return row(c)


class CatalogueImport(BaseModel):
    catalogue: str = Field(min_length=1, max_length=64)
    source_url: str = Field(min_length=1)
    controls: list[ControlIn] = Field(min_length=1, max_length=5000)


@router.post("/catalogues/import")
def import_catalogue(body: CatalogueImport, ctx: OrgContext = Depends(require_org("admin")), db: Session = Depends(get_db)):
    """Import a control catalogue supplied by an authorised user (e.g. an ISM extract they hold). Nothing is bundled:
    the platform does not invent catalogue content. Idempotent on (catalogue, control_ref)."""
    existing = {c.control_ref: c for c in db.scalars(select(SecurityControl).where(
        SecurityControl.organisation_id == ctx.organisation_id, SecurityControl.catalogue == body.catalogue))}
    created = updated = 0
    for c in body.controls:
        ref = c.control_ref
        if ref and ref in existing:
            existing[ref].name, existing[ref].description = c.name, c.description
            updated += 1
        else:
            db.add(SecurityControl(organisation_id=ctx.organisation_id, name=c.name, catalogue=body.catalogue,
                                   control_ref=ref, description=c.description))
            created += 1
    audit(db, ctx, "control.catalogue_import", "organisation", ctx.organisation_id,
          {"catalogue": body.catalogue, "source_url": body.source_url, "created": created, "updated": updated})
    db.commit()
    return {"created": created, "updated": updated}


class AssessmentIn(BaseModel):
    asset_id: uuid.UUID | None = None
    claimed: bool = True
    effectiveness: str = "unknown"
    effectiveness_evidenced: bool = False
    evidence_ids: list[str] = Field(default_factory=list)


@router.get("/assessments")
def list_assessments(control_id: uuid.UUID | None = None, asset_id: uuid.UUID | None = None, page_no: int = Query(1, alias="page"),
                     page_size: int = 50, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    st = select(ControlAssessment).where(ControlAssessment.organisation_id == ctx.organisation_id).order_by(ControlAssessment.created_at.desc())
    if control_id:
        st = st.where(ControlAssessment.control_id == control_id)
    if asset_id:
        st = st.where(ControlAssessment.asset_id == asset_id)
    return paginate(db, st, page_no, page_size, lambda r: row(r[0]))


@router.get("/{control_id}")
def get_control(control_id: uuid.UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    c = get_owned(db, SecurityControl, control_id, ctx, "Control")
    assessments = db.scalars(select(ControlAssessment).where(ControlAssessment.organisation_id == ctx.organisation_id,
                                                              ControlAssessment.control_id == c.id).order_by(ControlAssessment.created_at.desc()))
    return {**row(c), "assessments": [row(a) for a in assessments]}


@router.patch("/{control_id}")
def update_control(control_id: uuid.UUID, body: ControlIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    c = get_owned(db, SecurityControl, control_id, ctx, "Control")
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    audit(db, ctx, "control.update", "control", c.id)
    db.commit()
    return row(c)


@router.post("/{control_id}/assessments", status_code=201)
def assess_control(control_id: uuid.UUID, body: AssessmentIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    """Append a control assessment (history preserved). Evidenced effectiveness needs real evidence ids."""
    c = get_owned(db, SecurityControl, control_id, ctx, "Control")
    if body.effectiveness not in EFFECT:
        raise HTTPException(422, f"effectiveness must be one of {sorted(EFFECT)}")
    if body.asset_id:
        get_owned(db, Asset, body.asset_id, ctx, "Asset")
    if body.effectiveness_evidenced:
        if not body.evidence_ids:
            raise HTTPException(422, "effectiveness_evidenced=true requires evidence_ids supporting the effectiveness claim")
        try:
            ev_ids = validate_evidence_refs(db, ctx.organisation_id, body.evidence_ids)
        except ValueError as e:
            raise HTTPException(422, str(e))
    else:
        ev_ids = []
    ca = ControlAssessment(organisation_id=ctx.organisation_id, control_id=c.id, asset_id=body.asset_id, claimed=body.claimed,
                           effectiveness=body.effectiveness, effectiveness_evidenced=body.effectiveness_evidenced,
                           assessed_at=datetime.now(UTC))
    db.add(ca)
    db.flush()
    for e in ev_ids:
        db.add(EvidenceLink(organisation_id=ctx.organisation_id, evidence_id=e, target_type="control_assessment", target_id=ca.id, relation="supports"))
    audit(db, ctx, "control.assess", "control", c.id, {"assessment_id": str(ca.id), "effectiveness": ca.effectiveness,
                                                        "evidenced": ca.effectiveness_evidenced})
    db.commit()
    return row(ca)
