"""In-app notifications with per-user preferences (stored in Organisation.settings['notifications']).

Email/other channels are NOT implemented; only in-app delivery exists. Nothing is ever sent to external parties.
"""
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import ROLE_RANK
from app.models import Notification, Organisation, OrganisationMembership

KINDS = {
    "risk.escalated": "A risk was escalated by an escalation rule",
    "risk.reassessed": "Risk reassessed after a change",
    "risk.acceptance_expiring": "A risk acceptance is expiring or expired",
    "remediation.overdue": "Remediation is overdue",
    "evidence.stale": "Evidence is stale",
    "assessment.missing_information": "High-impact information is missing",
    "plan.outdated": "A plan or recommendation may be outdated",
    "policy.deadline": "A policy requirement deadline is approaching",
    "policy.evidence_changed": "Evidence for an organisation-confirmed requirement changed",
}


def user_prefs(org: Organisation, user_id: uuid.UUID) -> dict:
    n = (org.settings or {}).get("notifications") or {}
    p = (n.get("users") or {}).get(str(user_id)) or {}
    return {"in_app": p.get("in_app", True), "muted_kinds": list(p.get("muted_kinds", []))}


def notify(db: Session, organisation_id: uuid.UUID, kind: str, title: str, body: str | None = None, *,
           target_type: str | None = None, target_id: uuid.UUID | None = None, min_role: str = "analyst",
           dedupe_hours: int = 24) -> int:
    org = db.get(Organisation, organisation_id)
    members = db.scalars(select(OrganisationMembership).where(OrganisationMembership.organisation_id == organisation_id))
    since = datetime.now(UTC) - timedelta(hours=dedupe_hours)
    n = 0
    for m in members:
        if ROLE_RANK.get(m.role, -1) < ROLE_RANK[min_role]:
            continue
        prefs = user_prefs(org, m.user_id)
        if not prefs["in_app"] or kind in prefs["muted_kinds"]:
            continue
        dup = db.scalar(select(Notification.id).where(
            Notification.organisation_id == organisation_id, Notification.user_id == m.user_id,
            Notification.kind == kind, Notification.target_id == target_id, Notification.created_at >= since,
            Notification.title == title).limit(1))
        if dup:
            continue
        db.add(Notification(organisation_id=organisation_id, user_id=m.user_id, kind=kind, title=title[:255],
                            body=body, target_type=target_type, target_id=target_id))
        n += 1
    return n
