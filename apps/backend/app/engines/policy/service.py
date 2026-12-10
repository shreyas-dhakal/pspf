"""Requirement assessment lifecycle (append-only) + coverage (no aggregate compliance percentage).

Three distinct stages, kept separate on purpose:
  1. COLLECTING EVIDENCE     - evidence_missing / in_progress / evidence_available   (system or user)
  2. COMPLETING THE ACTIVITY - org_confirmed (organisation attests the activity is complete; approver+ with justification)
  3. REGULATORY CONFORMITY   - NEVER determined by this platform. Only the regulator can verify conformity.
"""
import uuid
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import ROLE_RANK
from app.engines.policy.evidence_map import requirement_evidence_status, suggested_status
from app.models import AuditEvent, PolicyRequirement, PolicyVersion, RequirementAssessment

STATUSES = ["not_assessed", "evidence_missing", "in_progress", "evidence_available", "pending_human_review",
            "org_confirmed", "not_applicable"]
EVIDENCE_STAGE = {"evidence_missing", "in_progress", "evidence_available"}
TRANSITIONS: dict[str, set[str]] = {
    "not_assessed": {"evidence_missing", "in_progress", "evidence_available", "pending_human_review", "not_applicable"},
    "evidence_missing": {"in_progress", "evidence_available", "pending_human_review", "not_applicable"},
    "in_progress": {"evidence_missing", "evidence_available", "pending_human_review", "not_applicable"},
    "evidence_available": {"evidence_missing", "in_progress", "pending_human_review", "not_applicable"},
    "pending_human_review": {"evidence_missing", "in_progress", "evidence_available", "org_confirmed", "not_applicable"},
    "org_confirmed": {"in_progress", "pending_human_review"},
    "not_applicable": {"not_assessed", "in_progress", "evidence_missing", "pending_human_review"},
}


class TransitionError(ValueError):
    pass


def current_assessment(db: Session, org: uuid.UUID, requirement_id: uuid.UUID, scope_id: uuid.UUID | None = None) -> RequirementAssessment | None:
    q = select(RequirementAssessment).where(RequirementAssessment.organisation_id == org,
                                            RequirementAssessment.requirement_id == requirement_id,
                                            RequirementAssessment.is_current.is_(True))
    q = q.where(RequirementAssessment.scope_id == scope_id) if scope_id else q.where(RequirementAssessment.scope_id.is_(None))
    return db.scalar(q)


def check_transition(current: str, new: str, *, role: str, justification: str | None, actor_is_system: bool,
                     evidence_state_ok: bool = True) -> None:
    if new not in STATUSES:
        raise TransitionError(f"Unknown status '{new}'")
    if new == current:
        raise TransitionError("Status unchanged")
    if new not in TRANSITIONS.get(current, set()):
        raise TransitionError(f"Transition {current} -> {new} is not allowed")
    if actor_is_system and new not in EVIDENCE_STAGE:
        raise TransitionError("The system may only set evidence-collection statuses")
    if new in ("org_confirmed", "not_applicable"):
        if ROLE_RANK.get(role, -1) < ROLE_RANK["approver"]:
            raise TransitionError(f"{new} requires the approver role or higher")
        if not (justification and justification.strip()):
            raise TransitionError(f"{new} requires a justification")
    if new == "org_confirmed" and not evidence_state_ok:
        raise TransitionError("org_confirmed requires every required evidence item to be satisfied (or a justification covering the gap)")


def set_status(db: Session, org: uuid.UUID, req: PolicyRequirement, new: str, *, actor: uuid.UUID | None, role: str,
               justification: str | None = None, owner_id: uuid.UUID | None = None, scope_id: uuid.UUID | None = None,
               system: bool = False) -> RequirementAssessment:
    cur = current_assessment(db, org, req.id, scope_id)
    cur_status = cur.status if cur else "not_assessed"
    ev_ok = True
    if new == "org_confirmed":
        items = requirement_evidence_status(db, org, req.id, req.required_evidence)
        ev_ok = all(i["state"] == "satisfied" for i in items) or bool(justification and len(justification.strip()) >= 20)
    check_transition(cur_status, new, role=role, justification=justification, actor_is_system=system, evidence_state_ok=ev_ok)
    if cur:
        cur.is_current = False
    ra = RequirementAssessment(organisation_id=org, requirement_id=req.id, scope_id=scope_id, status=new,
                               justification=justification, owner_id=owner_id or (cur.owner_id if cur else None),
                               reviewed_by=actor if new in ("org_confirmed", "not_applicable", "pending_human_review") else None,
                               is_current=True)
    db.add(ra)
    db.flush()
    db.add(AuditEvent(organisation_id=org, actor_user_id=actor, action="policy.requirement_status",
                      target_type="requirement", target_id=req.id,
                      detail={"from": cur_status, "to": new, "system": system, "justification": justification}))
    return ra


def refresh_from_platform(db: Session, org: uuid.UUID, version_id: uuid.UUID | None = None) -> dict:
    """Append system assessments for evidence-collection stage only. Never touches org_confirmed/not_applicable/
    pending_human_review (humans own those); instead reports requirements whose evidence regressed."""
    q = select(PolicyRequirement)
    if version_id:
        q = q.where(PolicyRequirement.policy_version_id == version_id)
    else:
        q = q.join(PolicyVersion, PolicyVersion.id == PolicyRequirement.policy_version_id).where(PolicyVersion.is_current.is_(True))
    changed, regressed = [], []
    for req in db.scalars(q):
        if not req.required_evidence:
            continue
        items = requirement_evidence_status(db, org, req.id, req.required_evidence)
        sug = suggested_status(items)
        cur = current_assessment(db, org, req.id)
        cs = cur.status if cur else "not_assessed"
        if cs in ("org_confirmed", "not_applicable", "pending_human_review"):
            if cs == "org_confirmed" and sug != "evidence_available":
                regressed.append(req.requirement_key)
            continue
        if sug and sug != cs:
            try:
                set_status(db, org, req, sug, actor=None, role="viewer", system=True,
                           justification="Automatic evidence-collection status from platform activity (not a conformity finding)")
                changed.append({"requirement": req.requirement_key, "from": cs, "to": sug})
            except TransitionError:
                pass
    return {"changed": changed, "org_confirmed_with_changed_evidence": regressed}


def coverage(db: Session, org: uuid.UUID, version_id: uuid.UUID) -> dict:
    """Counts only. Deliberately NO aggregate percentage / score."""
    reqs = list(db.scalars(select(PolicyRequirement).where(PolicyRequirement.policy_version_id == version_id)))
    cur = {a.requirement_id: a for a in db.scalars(select(RequirementAssessment).where(
        RequirementAssessment.organisation_id == org, RequirementAssessment.is_current.is_(True),
        RequirementAssessment.scope_id.is_(None)))}
    by_status: Counter = Counter()
    by_ob: dict[str, Counter] = {}
    missing_evidence: list[dict] = []
    deadlines: list[dict] = []
    for r in reqs:
        st = cur[r.id].status if r.id in cur else "not_assessed"
        by_status[st] += 1
        by_ob.setdefault(r.obligation_type, Counter())[st] += 1
        if r.required_evidence:
            items = requirement_evidence_status(db, org, r.id, r.required_evidence)
            gaps = [i["key"] for i in items if i["state"] in ("missing", "partial", "attestation_required")]
            if gaps:
                missing_evidence.append({"requirement": r.requirement_key, "missing_or_partial": gaps})
        if r.deadline:
            deadlines.append({"requirement": r.requirement_key, "deadline": r.deadline.isoformat(), "status": st})
    return {
        "total_requirements": len(reqs),
        "by_status": {s: by_status.get(s, 0) for s in STATUSES},
        "by_obligation_type": {k: dict(v) for k, v in by_ob.items()},
        "stages": {
            "collecting_evidence": {s: by_status.get(s, 0) for s in sorted(EVIDENCE_STAGE)},
            "activity_completion_confirmed_by_organisation": by_status.get("org_confirmed", 0),
            "regulatory_conformity_verified": "not determined by this platform",
        },
        "requirements_with_evidence_gaps": missing_evidence,
        "deadlines": sorted(deadlines, key=lambda d: d["deadline"]),
        "notice": "Counts only. This platform does not compute a compliance score, is not government-approved, and cannot certify conformity.",
    }
