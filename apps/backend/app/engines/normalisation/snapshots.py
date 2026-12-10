from datetime import UTC, datetime

from app.engines.normalisation.store import scoped
from app.models import ScanSnapshot


def changes(previous, current):
    return {"new": sorted(current.keys() - previous.keys()), "resolved": sorted(previous.keys() - current.keys()),
            "changed": sorted(key for key in current.keys() & previous.keys() if current[key] != previous[key])}


def snapshot_coverage(snapshot):
    data = snapshot.diff_from_previous or {}
    coverage = data.get("vulnerability_coverage", "unassessed")
    errors = data.get("scanner_errors", {})
    return {
        "vulnerability_coverage": coverage,
        "finding_count": snapshot.finding_count if coverage == "assessed" or snapshot.finding_count else None,
        "scanner_errors": errors,
        "warnings": ["Vulnerability coverage is unassessed because a scanner did not complete."] if errors else [],
    }


def create_snapshot(db, org, scan, source_key, assets, findings=None, methods=None, scanner_errors=None):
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
    coverage = "assessed" if findings is not None and methods and not scanner_errors else "unassessed"
    comparable = coverage == "assessed" and (not prior or (
        previous.get("vulnerability_coverage") == "assessed" and previous.get("finding_methods") == methods))
    finding_changes = changes(previous_findings, findings) if comparable else None
    diff = {"source_key": source_key, "inventory": current, "findings": findings,
            "vulnerability_coverage": coverage, "scanner_errors": scanner_errors or {},
            "finding_methods": methods, "finding_comparison_available": comparable,
            "inventory_changes": changes(previous.get("inventory", {}), current),
            "finding_changes": finding_changes,
            "previous_snapshot_id": str(prior.id) if prior else None}
    snapshot = ScanSnapshot(organisation_id=org, scan_job_id=scan.id, scope_id=scan.scope_id,
                            taken_at=datetime.now(UTC), asset_count=len(current),
                            finding_count=len(findings) if findings is not None else 0, diff_from_previous=diff)
    db.add(snapshot)
    db.flush()
    return snapshot
