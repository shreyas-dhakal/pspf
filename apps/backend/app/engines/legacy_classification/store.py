import uuid

from sqlalchemy import select

from app.core.evidence import record_evidence
from app.engines.legacy_classification.rules import classify, definition
from app.engines.normalisation.store import evidence_ids, scoped
from app.models import Evidence, ExtractedContextItem, LegacyClassification, LifecycleRecord, PolicyFramework, PolicyVersion


def recompute(db, org, asset, context_items):
    lifecycle = db.scalar(scoped(LifecycleRecord, org).where(
        LifecycleRecord.asset_id == asset.id, LifecycleRecord.is_current))
    values, provenance, conflicts = {}, {}, set()
    support_key = "out_of_support_and_extended_support"
    if lifecycle:
        source_ids = evidence_ids(db, org, "lifecycle_record", lifecycle.id)
        if lifecycle.state in {"eol", "end_all_verified_support", "extended_support", "supported", "approaching_eos"}:
            if lifecycle.state != "end_all_verified_support":
                values["end_of_life"] = lifecycle.state == "eol" if lifecycle.state != "extended_support" else None
            values[support_key] = lifecycle.state in {"eol", "end_all_verified_support"}
        elif lifecycle.state == "conflicting":
            conflicts |= {"end_of_life", support_key}
        provenance.update({"end_of_life": source_ids, support_key: source_ids})
    accepted = set(definition()["categories"]["B"])
    for item in context_items:
        data = item.payload
        key = data.get("criterion") or item.item_type
        if str(data.get("asset_id") or data.get("target_id")) != str(asset.id):
            continue
        value = data.get("value")
        if isinstance(value, str):
            value = {"true": True, "false": False}.get(value)
        if key not in accepted or not isinstance(value, bool):
            continue
        try:
            requested = {uuid.UUID(str(ref)) for ref in item.evidence_ids}
        except (ValueError, TypeError):
            continue
        if not requested:
            continue
        records = list(db.scalars(select(Evidence.id).where(
            Evidence.organisation_id == org, Evidence.id.in_(requested), Evidence.verification_status != "rejected")))
        if set(records) != requested:
            continue
        provenance[key] = sorted(set(provenance.get(key, [])) | {str(ref) for ref in records})
        if key in conflicts or (key in values and values[key] != value):
            conflicts.add(key)
            values[key] = None
        else:
            values[key] = value
    state, criteria, missing = classify(values, conflicts, provenance)
    version = db.scalar(select(PolicyVersion.id).join(PolicyFramework, PolicyVersion.framework_id == PolicyFramework.id)
                        .where(PolicyFramework.key == "pspf-direction-002-2026", PolicyVersion.version == "2026-09"))
    current = db.scalar(scoped(LegacyClassification, org).where(
        LegacyClassification.asset_id == asset.id, LegacyClassification.is_current).with_for_update())
    if current and current.criteria == criteria and current.policy_version_id == version:
        return current
    if current:
        current.is_current = False
    categories = definition()["categories"]
    explanation = " | ".join(f"{label}: " + ", ".join(f"{key}={criteria[key]['value']}" for key in group)
                             for label, group in categories.items())
    row = LegacyClassification(organisation_id=org, asset_id=asset.id, policy_version_id=version, state=state, criteria=criteria,
                               explanation=explanation, missing_information=missing)
    db.add(row)
    db.flush()
    record_evidence(db, organisation_id=org, source_type="policy",
                    source_identifier=definition()["criteria_version"], source_location=definition()["sources"][0],
                    source_version=definition()["criteria_version"],
                    collector="legacy_classification", kind="inference",
                    content={"asset_id": str(asset.id), "state": state, "criteria": criteria},
                    reference_ids=sorted({ref for refs in provenance.values() for ref in refs}),
                    link_to=[("legacy_classification", row.id, "supports")])
    return row


def context_for_organisation(db, org):
    indexed = {}
    for item in db.scalars(scoped(ExtractedContextItem, org).where(
        ExtractedContextItem.review_status.in_(["confirmed", "approved", "accepted", "verified"]))):
        target = item.payload.get("asset_id") or item.payload.get("target_id")
        if target:
            indexed.setdefault(str(target), []).append(item)
    return indexed
