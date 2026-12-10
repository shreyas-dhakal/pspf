"""Deterministic missing-information engine.

Impact score (0-100) = base weight of the unknown (how much it changes classification/remediation decisions)
  + 20 if the asset has an open KEV-listed finding, + 10 if it has any open high/critical finding,
  + 15 if its current legacy classification is potential_legacy / insufficient_information / conflicting_evidence,
  + 10 if it is publicly exposed (or exposure unknown), capped at 100. Questions are ranked by this score.
"""
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Asset, AssetRelationship, BusinessProcess, LegacyClassification, LifecycleRecord, MissingInformationItem,
    VendorSupportRecord,
)

BASE = {
    "exposure_unknown": 70, "no_process_mapping": 65, "lifecycle_unknown": 55, "owner_unknown": 40,
    "support_record_missing": 35, "process_recovery_unknown": 45, "process_sensitivity_unknown": 50,
    "process_criticality_unknown": 60, "deployment_unverified": 30,
}
HIGH_IMPACT = 60
UNCERTAIN_CLASS = {"potential_legacy", "insufficient_information", "conflicting_evidence"}


def _upsert(db: Session, org: uuid.UUID, existing: dict, key: str, target_type: str, target_id: uuid.UUID, question: str,
            why: str, score: float, scope_id: uuid.UUID | None) -> bool:
    row = existing.get((key, target_id))
    if row:
        row.impact_score = score
        row.question = question
        if row.status == "answered" and row.answer and row.answer.startswith("Resolved:"):
            row.status, row.answer = "open", None  # the gap re-appeared
        return row.status == "open" and score >= HIGH_IMPACT
    db.add(MissingInformationItem(organisation_id=org, scope_id=scope_id, question=question, reason=f"{key}: {why}",
                                  impact_score=score, target_type=target_type, target_id=target_id, status="open"))
    return score >= HIGH_IMPACT


def refresh_missing_information(db: Session, org: uuid.UUID, limit_assets: int = 5000) -> dict:
    from app.engines.risk_assessment.service import current_findings

    assets = list(db.scalars(select(Asset).where(Asset.organisation_id == org, Asset.status != "retired").limit(limit_assets)))
    aid = [a.id for a in assets]
    lc = {r.asset_id: r.state for r in db.scalars(select(LifecycleRecord).where(
        LifecycleRecord.organisation_id == org, LifecycleRecord.is_current.is_(True)))}
    cls = {c.asset_id: c.state for c in db.scalars(select(LegacyClassification).where(
        LegacyClassification.organisation_id == org, LegacyClassification.is_current.is_(True)))}
    support = {s.asset_id for s in db.scalars(select(VendorSupportRecord).where(VendorSupportRecord.organisation_id == org))}
    mapped = {r.target_node_id for r in db.scalars(select(AssetRelationship).where(
        AssetRelationship.organisation_id == org, AssetRelationship.source_node_type == "business_process",
        AssetRelationship.target_node_type == "asset", AssetRelationship.review_status == "confirmed"))}
    fnd: dict[uuid.UUID, list] = {}
    for f, v in current_findings(db, org, aid):
        fnd.setdefault(f.asset_id, []).append((f, v))
    existing: dict[tuple[str, uuid.UUID], MissingInformationItem] = {}
    for m in db.scalars(select(MissingInformationItem).where(MissingInformationItem.organisation_id == org)):
        if m.reason and ":" in m.reason and m.target_id:
            existing[(m.reason.split(":", 1)[0], m.target_id)] = m
    wanted: set[tuple[str, uuid.UUID]] = set()
    high = 0

    def ctx_boost(a: Asset) -> float:
        b = 0.0
        fs = fnd.get(a.id, [])
        if any(v.kev_listed for _, v in fs):
            b += 20
        if any((v.severity or "").lower() in ("high", "critical") for _, v in fs):
            b += 10
        if cls.get(a.id) in UNCERTAIN_CLASS:
            b += 15
        if a.external_exposure in ("public", "unknown"):
            b += 10
        return b

    for a in assets:
        b = ctx_boost(a)
        checks = []
        if a.external_exposure == "unknown":
            checks.append(("exposure_unknown", f"Is '{a.name}' reachable from the internet or other untrusted networks?",
                           "External exposure is unknown, so exploitation likelihood and escalation rules cannot be evaluated."))
        if a.id not in mapped and a.asset_type in ("application", "server", "database", "virtual_machine", "cloud_service", "third_party_system"):
            checks.append(("no_process_mapping", f"Which business process(es) depend on '{a.name}'?",
                           "No confirmed business-process mapping: business criticality and impact are unknown."))
        if lc.get(a.id, "unknown") in ("unknown", "conflicting"):
            checks.append(("lifecycle_unknown", f"What is the vendor support / end-of-life status of '{a.name}' {a.version or ''}?".replace("  ", " "),
                           "Lifecycle state is unknown or conflicting; legacy classification is affected."))
        if a.business_owner_id is None:
            checks.append(("owner_unknown", f"Who is the accountable business owner of '{a.name}'?",
                           "No accountable owner recorded; risk ownership and treatment approval are blocked."))
        if a.id not in support and lc.get(a.id) in ("extended_support", "end_standard_support", "eol", "end_all_verified_support", "approaching_eos"):
            checks.append(("support_record_missing", f"Does the organisation hold a support or extended-support contract for '{a.name}'?",
                           "No support entitlement recorded for a product at/near end of standard support."))
        if a.deployment_state in ("declared", "unknown") and fnd.get(a.id):
            checks.append(("deployment_unverified", f"Is '{a.name}' actually deployed in production?",
                           "Findings exist for an asset whose deployment is only declared/unverified."))
        for key, q, why in checks:
            wanted.add((key, a.id))
            high += _upsert(db, org, existing, key, "asset", a.id, q, why, min(100.0, BASE[key] + b), a.scope_id)

    for p in db.scalars(select(BusinessProcess).where(BusinessProcess.organisation_id == org, BusinessProcess.review_status != "rejected")):
        checks = []
        if p.criticality in ("unknown", "", None):
            checks.append(("process_criticality_unknown", f"How critical is the business process '{p.name}'?", "Criticality unknown; impact of dependent assets cannot be rated."))
        if (p.data_sensitivity or "unknown") == "unknown":
            checks.append(("process_sensitivity_unknown", f"What is the highest data sensitivity handled by '{p.name}'?", "Data sensitivity unknown."))
        if not p.recovery_requirements and (p.is_critical or p.criticality in ("critical", "high")):
            checks.append(("process_recovery_unknown", f"What are the RTO/RPO recovery requirements of '{p.name}'?", "Critical process without stated recovery requirements."))
        for key, q, why in checks:
            wanted.add((key, p.id))
            high += _upsert(db, org, existing, key, "business_process", p.id, q, why, float(BASE[key]), None)

    resolved = 0
    for (key, tid), row in existing.items():
        if (key, tid) not in wanted and row.status == "open":
            row.status, row.answer = "answered", "Resolved: the information is now recorded in the platform."
            resolved += 1
    db.flush()
    open_n = len([1 for r in existing.values() if r.status == "open"]) + len(wanted - set(existing))
    return {"open": open_n, "open_high_impact": high, "resolved": resolved}
