"""Maps platform activity (read-only from shared tables) to requirement evidence items.

An item is: satisfied | partial | missing | attestation_required. Platform collectors only report FACTS about
activity in this platform (e.g. 'N assets inventoried'). They never assert regulatory conformity.
"""
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    ApprovalRecord, Application, Asset, AssessmentScope, Evidence, EvidenceLink, LegacyClassification,
    RationalisationCandidate, ReductionTarget, RemediationProject, Report, Roadmap, TreatmentOption,
)


def _count(db: Session, stmt) -> int:
    return db.scalar(stmt) or 0


def _collect(db: Session, org: uuid.UUID, name: str) -> tuple[str, dict]:
    A = Asset
    if name == "scope_defined":
        n = _count(db, select(func.count()).select_from(AssessmentScope).where(AssessmentScope.organisation_id == org, AssessmentScope.status == "active"))
        return ("satisfied" if n else "missing"), {"active_scopes": n}
    if name == "inventory_present":
        n = _count(db, select(func.count()).select_from(A).where(A.organisation_id == org, A.status != "retired"))
        return ("satisfied" if n else "missing"), {"assets": n}
    if name == "classifications_present":
        rows = db.execute(select(LegacyClassification.state, func.count()).where(
            LegacyClassification.organisation_id == org, LegacyClassification.is_current.is_(True)).group_by(LegacyClassification.state)).all()
        total = sum(c for _, c in rows)
        assets = _count(db, select(func.count()).select_from(A).where(A.organisation_id == org, A.status != "retired"))
        st = "missing" if not total else ("satisfied" if total >= assets else "partial")
        return st, {"classified_assets": total, "assets": assets, "by_state": {s: c for s, c in rows}}
    if name == "exposure_recorded":
        total = _count(db, select(func.count()).select_from(A).where(A.organisation_id == org, A.status != "retired"))
        known = _count(db, select(func.count()).select_from(A).where(A.organisation_id == org, A.status != "retired", A.external_exposure != "unknown"))
        st = "missing" if not known else ("satisfied" if known >= total else "partial")
        return st, {"assets_with_known_exposure": known, "assets": total}
    if name == "on_behalf_recorded":
        n = _count(db, select(func.count()).select_from(Application).where(Application.organisation_id == org, Application.managed_on_behalf_of.is_not(None)))
        return ("satisfied" if n else "attestation_required"), {"applications_managed_on_behalf": n}
    if name == "plan_document":
        n = _count(db, select(func.count()).select_from(Report).where(Report.organisation_id == org, Report.report_type.ilike("%plan%")))
        return ("satisfied" if n else "missing"), {"plan_reports": n}
    if name == "plan_approved":
        ids = list(db.scalars(select(Report.id).where(Report.organisation_id == org, Report.report_type.ilike("%plan%"))))
        n = _count(db, select(func.count()).select_from(ApprovalRecord).where(
            ApprovalRecord.organisation_id == org, ApprovalRecord.target_type == "report", ApprovalRecord.target_id.in_(ids),
            ApprovalRecord.decision == "approved")) if ids else 0
        return ("satisfied" if n else "missing"), {"approvals": n}
    if name == "reduction_target":
        n = _count(db, select(func.count()).select_from(ReductionTarget).where(
            ReductionTarget.organisation_id == org, ReductionTarget.status == "approved", ReductionTarget.target_value.is_not(None)))
        drafts = _count(db, select(func.count()).select_from(ReductionTarget).where(ReductionTarget.organisation_id == org))
        return ("satisfied" if n else ("partial" if drafts else "missing")), {"approved_targets": n, "all_targets": drafts}
    if name == "prioritisation":
        r = _count(db, select(func.count()).select_from(Roadmap).where(Roadmap.organisation_id == org, Roadmap.solver_result.is_not(None)))
        p = _count(db, select(func.count()).select_from(RemediationProject).where(RemediationProject.organisation_id == org))
        return ("satisfied" if r and p else ("partial" if r or p else "missing")), {"roadmaps_with_result": r, "projects": p}
    if name == "mitigations":
        done = _count(db, select(func.count()).select_from(TreatmentOption).where(
            TreatmentOption.organisation_id == org, TreatmentOption.status.in_(["approved", "in_progress", "implemented", "verified"])))
        anyn = _count(db, select(func.count()).select_from(TreatmentOption).where(TreatmentOption.organisation_id == org))
        return ("satisfied" if done else ("partial" if anyn else "missing")), {"approved_or_implemented_options": done, "all_options": anyn}
    if name == "rationalisation":
        n = _count(db, select(func.count()).select_from(RationalisationCandidate).where(RationalisationCandidate.organisation_id == org))
        return ("satisfied" if n else "missing"), {"candidates": n}
    if name == "sogs_scope_inventory":
        ids = list(db.scalars(select(AssessmentScope.id).where(AssessmentScope.organisation_id == org, AssessmentScope.includes_sogs.is_(True))))
        n = _count(db, select(func.count()).select_from(A).where(A.organisation_id == org, A.scope_id.in_(ids))) if ids else 0
        return ("satisfied" if n else ("partial" if ids else "missing")), {"sogs_scopes": len(ids), "assets_in_sogs_scopes": n}
    return "attestation_required", {"note": f"unknown collector {name}"}


def requirement_evidence_status(db: Session, org: uuid.UUID, requirement_id: uuid.UUID, required: list[dict] | None) -> list[dict]:
    """Per required-evidence item: state + facts + linked manual evidence ids."""
    links = list(db.execute(select(EvidenceLink.relation, EvidenceLink.evidence_id, Evidence.verification_status).join(
        Evidence, Evidence.id == EvidenceLink.evidence_id).where(
        EvidenceLink.organisation_id == org, EvidenceLink.target_type == "requirement",
        EvidenceLink.target_id == requirement_id, Evidence.verification_status != "rejected")).all())
    out = []
    for item in required or []:
        key = item["key"]
        manual = [str(e) for rel, e, _ in links if rel == f"supports:{key}"]
        if item.get("source") == "platform":
            state, facts = _collect(db, org, item.get("collector", key))
            if state in ("missing", "attestation_required") and manual:
                state = "satisfied"
        else:
            state, facts = ("satisfied" if manual else "missing"), {}
        out.append({"key": key, "description": item["description"], "source": item.get("source"), "state": state,
                    "platform_facts": facts, "manual_evidence_ids": manual,
                    "origin": item.get("origin")})
    return out


def suggested_status(items: list[dict]) -> str | None:
    """Evidence-collection stage only. Never returns a completion/conformity status."""
    if not items:
        return None
    ok = [i["state"] in ("satisfied",) for i in items]
    some = [i["state"] in ("satisfied", "partial") for i in items]
    if all(ok):
        return "evidence_available"
    if any(some):
        return "in_progress"
    return "evidence_missing"
