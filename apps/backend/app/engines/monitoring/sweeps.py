"""Periodic monitoring checks (Celery beat). Each check only notifies/flags; none submits anything externally."""
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.monitoring.notify import notify
from app.engines.risk_assessment.config import load_config
from app.jobs.celery_app import JobContext, create_job, enqueue, register
from app.models import (
    ApprovalRecord, AuditEvent, Evidence, Organisation, PolicyRequirement, RemediationProject, RequirementAssessment,
    RiskScenario, TreatmentAction, TreatmentOption,
)

DONE = ("implemented", "verified", "rejected", "done", "complete", "completed", "cancelled")


def stale_evidence(db: Session, org: uuid.UUID) -> dict:
    days = load_config(db, org).stale_evidence_days
    cutoff = datetime.now(UTC) - timedelta(days=days)
    rows = list(db.scalars(select(Evidence).where(Evidence.organisation_id == org, Evidence.collected_at < cutoff,
                                                  Evidence.verification_status == "verified")))
    for e in rows:
        e.verification_status = "stale"
    unverified_old = db.scalar(select(func.count()).select_from(Evidence).where(
        Evidence.organisation_id == org, Evidence.collected_at < cutoff, Evidence.verification_status == "unverified"))
    if rows:
        notify(db, org, "evidence.stale", f"{len(rows)} verified evidence record(s) are now stale",
               f"Older than {days} days; re-verify or re-collect.", min_role="analyst", dedupe_hours=24 * 6)
        db.add(AuditEvent(organisation_id=org, action="monitoring.evidence_marked_stale", detail={"count": len(rows)}))
    return {"marked_stale": len(rows), "unverified_older_than_threshold": unverified_old, "threshold_days": days}


def expiring_acceptances(db: Session, org: uuid.UUID, within_days: int = 30) -> dict:
    now = datetime.now(UTC)
    recs = list(db.scalars(select(ApprovalRecord).where(
        ApprovalRecord.organisation_id == org, ApprovalRecord.target_type == "risk_acceptance").order_by(ApprovalRecord.created_at.desc())))
    latest: dict[uuid.UUID, ApprovalRecord] = {}
    for r in recs:
        latest.setdefault(r.target_id, r)
    expiring = expired = 0
    for tid, r in latest.items():
        if r.decision != "approved" or not r.expires_at:
            continue
        sc = db.get(RiskScenario, tid)
        if not sc or sc.organisation_id != org:
            continue
        if r.expires_at <= now:
            expired += 1
            if sc.status == "accepted":
                sc.status = "open"  # acceptance lapsed: risk is open again; history retained in ApprovalRecord
                db.add(AuditEvent(organisation_id=org, action="risk.acceptance_expired", target_type="risk", target_id=sc.id))
            notify(db, org, "risk.acceptance_expiring", f"Risk acceptance expired: {sc.title[:180]}",
                   "The acceptance has lapsed and the risk requires a new treatment or acceptance decision.",
                   target_type="risk", target_id=sc.id, min_role="approver")
        elif r.expires_at <= now + timedelta(days=within_days):
            expiring += 1
            notify(db, org, "risk.acceptance_expiring", f"Risk acceptance expiring: {sc.title[:180]}",
                   f"Expires {r.expires_at.date().isoformat()}", target_type="risk", target_id=sc.id, min_role="approver")
    return {"expiring": expiring, "expired": expired}


def overdue_remediation(db: Session, org: uuid.UUID) -> dict:
    today = date.today()
    opts = list(db.scalars(select(TreatmentOption).where(
        TreatmentOption.organisation_id == org, TreatmentOption.due_date < today, TreatmentOption.status.notin_(DONE))))
    projs = list(db.scalars(select(RemediationProject).where(
        RemediationProject.organisation_id == org, RemediationProject.deadline < today, RemediationProject.status.notin_(DONE))))
    acts = list(db.scalars(select(TreatmentAction).where(
        TreatmentAction.organisation_id == org, TreatmentAction.due_date < today, TreatmentAction.status.notin_(DONE))))
    for o in opts:
        notify(db, org, "remediation.overdue", f"Treatment overdue: {o.kind}", o.description[:300],
               target_type="treatment", target_id=o.id, min_role="analyst", dedupe_hours=24 * 6)
    for p in projs:
        notify(db, org, "remediation.overdue", f"Remediation project overdue: {p.name[:180]}", None,
               target_type="project", target_id=p.id, min_role="analyst", dedupe_hours=24 * 6)
    for a in acts:
        notify(db, org, "remediation.overdue", "Treatment action overdue", a.description[:300],
               target_type="treatment_action", target_id=a.id, min_role="analyst", dedupe_hours=24 * 6)
    return {"options": len(opts), "projects": len(projs), "actions": len(acts)}


def missing_information(db: Session, org: uuid.UUID) -> dict:
    from app.engines.business_context.missing_info import refresh_missing_information
    r = refresh_missing_information(db, org)
    if r["open_high_impact"]:
        notify(db, org, "assessment.missing_information", f"{r['open_high_impact']} high-impact information gap(s) block better assessments",
               "Open the Missing information list, ranked by impact.", min_role="analyst", dedupe_hours=24 * 6)
    return r


def policy_deadlines(db: Session, org: uuid.UUID, within_days: int = 90) -> dict:
    today = date.today()
    reqs = list(db.scalars(select(PolicyRequirement).where(PolicyRequirement.deadline.is_not(None),
                                                           PolicyRequirement.obligation_type == "mandatory",
                                                           PolicyRequirement.deadline <= today + timedelta(days=within_days))))
    n = 0
    for r in reqs:
        cur = db.scalar(select(RequirementAssessment).where(
            RequirementAssessment.organisation_id == org, RequirementAssessment.requirement_id == r.id,
            RequirementAssessment.is_current.is_(True)))
        if cur and cur.status in ("org_confirmed", "not_applicable"):
            continue
        n += 1
        left = (r.deadline - today).days
        notify(db, org, "policy.deadline", f"Requirement {r.requirement_key}: " + (f"{left} days to deadline" if left >= 0 else "deadline passed"),
               f"Deadline {r.deadline.isoformat()} (as stated in the source direction). Current status: {cur.status if cur else 'not_assessed'}.",
               target_type="requirement", target_id=r.id, min_role="approver", dedupe_hours=24 * 6)
    return {"requirements_approaching_or_past_deadline": n}


def run_all(db: Session, org: uuid.UUID) -> dict:
    out = {}
    for name, fn in (("stale_evidence", stale_evidence), ("expiring_acceptances", expiring_acceptances),
                     ("overdue_remediation", overdue_remediation), ("missing_information", missing_information),
                     ("policy_deadlines", policy_deadlines)):
        try:
            out[name] = fn(db, org)
            db.flush()
        except Exception as e:  # noqa: BLE001  one failing check must not stop the others
            db.rollback()
            out[name] = {"error": f"{type(e).__name__}: {e}"}
    return out


@register("monitoring.sweep")
def _sweep(ctx: JobContext) -> dict:
    ctx.progress(0.1, "Running monitoring checks")
    res = run_all(ctx.db, ctx.organisation_id)
    ctx.db.commit()
    return res


def dispatch_sweeps(db: Session) -> int:
    """Create + enqueue one sweep job per organisation (6-hour idempotency bucket)."""
    bucket = datetime.now(UTC).strftime("%Y%m%d") + f"-{datetime.now(UTC).hour // 6}"
    n = 0
    for org_id in db.scalars(select(Organisation.id)):
        job = create_job(db, org_id, "monitoring.sweep", {}, idempotency_key=f"sweep:{org_id}:{bucket}")
        if job.status == "queued" and not job.celery_task_id:
            enqueue(job)
            n += 1
    return n
