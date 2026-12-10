"""Cross-cutting assessment overview + history (risk assessments and requirement assessments are append-only)."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import OrgContext, require_org
from app.engines.risk_assessment.apiutil import paginate, row
from app.jobs.celery_app import create_job, enqueue
from app.models import MissingInformationItem, RequirementAssessment, RiskAssessment, RiskScenario

router = APIRouter()


@router.get("/overview")
def overview(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    org = ctx.organisation_id
    A = RiskAssessment
    by_res = dict(db.execute(select(A.residual_rating, func.count()).where(A.organisation_id == org, A.is_current.is_(True)).group_by(A.residual_rating)).all())
    esc = db.scalar(select(func.count()).select_from(A).where(A.organisation_id == org, A.is_current.is_(True), A.escalation_rules_applied.is_not(None)))
    scen = db.scalar(select(func.count()).select_from(RiskScenario).where(RiskScenario.organisation_id == org))
    unrev = db.scalar(select(func.count()).select_from(RiskScenario).where(RiskScenario.organisation_id == org, RiskScenario.review_status == "unreviewed"))
    mi = db.scalar(select(func.count()).select_from(MissingInformationItem).where(MissingInformationItem.organisation_id == org, MissingInformationItem.status == "open"))
    req = dict(db.execute(select(RequirementAssessment.status, func.count()).where(RequirementAssessment.organisation_id == org,
                                                                                  RequirementAssessment.is_current.is_(True)).group_by(RequirementAssessment.status)).all())
    return {"risk_scenarios": scen, "unreviewed_scenarios": unrev, "current_residual_ratings": by_res, "escalated": esc,
            "open_missing_information": mi, "requirement_statuses_recorded": req,
            "notice": "Counts only; no aggregate score is computed."}


@router.get("/history")
def history(target_type: str = Query(pattern="^(risk|requirement)$"), target_id: uuid.UUID = Query(),
            page_no: int = Query(1, alias="page"), page_size: int = 50, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    if target_type == "risk":
        st = select(RiskAssessment).where(RiskAssessment.organisation_id == ctx.organisation_id, RiskAssessment.scenario_id == target_id).order_by(RiskAssessment.created_at.desc())
    else:
        st = select(RequirementAssessment).where(RequirementAssessment.organisation_id == ctx.organisation_id,
                                                 RequirementAssessment.requirement_id == target_id).order_by(RequirementAssessment.created_at.desc())
    return paginate(db, st, page_no, page_size, lambda r: row(r[0]))


@router.post("/recalculate", status_code=202)
def recalc(ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    """Regenerate scenarios and reassess everything in this organisation (job)."""
    job = create_job(db, ctx.organisation_id, "risk.recalculate", {"reason": f"full recalculation by user {ctx.user.id}"}, created_by=ctx.user.id)
    enqueue(job)
    return {"job_id": str(job.id)}
