from datetime import UTC, datetime

from app.engines.normalisation.store import scoped
from app.models import ScanSnapshot


def changes(previous, current):
    return {"new": sorted(current.keys() - previous.keys()), "resolved": sorted(previous.keys() - current.keys()),
            "changed": sorted(key for key in current.keys() & previous.keys() if current[key] != previous[key])}


def create_snapshot(db, org, scan, source_key, assets, findings=None, methods=None):
    query = scoped(ScanSnapshot, org).where(
        ScanSnapshot.scope_id == scan.scope_id,
        ScanSnapshot.diff_from_previous["source_key"].as_string() == source_key,
    ).order_by(ScanSnapshot.taken_at.desc()).limit(1)
    prior = db.scalar(query)
    previous = prior.diff_from_previous if prior else {}
    current = {
        str(asset.id): {"type": asset.asset_type, "name": asset.name, "version": asset.version,
                        "deployment_state": asset.deployment_state, "purl": asset.purl,
                        "cpe": asset.cpe, "deployment_id": asset.deployment_id, "attributes": asset.attributes}
        for asset in assets
    }
    previous_findings = previous.get("findings") or {}
    comparable = not prior or (previous.get("finding_methods") == methods and previous.get("findings") is not None)
    finding_changes = changes(previous_findings, findings) if findings is not None else None
    if finding_changes and not comparable:
        finding_changes["resolved"] = []
    diff = {"source_key": source_key, "inventory": current, "findings": findings,
            "finding_methods": methods, "finding_comparison_available": comparable and findings is not None,
            "inventory_changes": changes(previous.get("inventory", {}), current),
            "finding_changes": finding_changes,
            "previous_snapshot_id": str(prior.id) if prior else None}
    snapshot = ScanSnapshot(organisation_id=org, scan_job_id=scan.id, scope_id=scan.scope_id,
                            taken_at=datetime.now(UTC), asset_count=len(current),
                            finding_count=len(findings) if findings is not None else 0, diff_from_previous=diff)
    db.add(snapshot)
    db.flush()
    return snapshot
