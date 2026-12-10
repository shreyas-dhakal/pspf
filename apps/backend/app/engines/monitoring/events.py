"""Event-driven reassessment pipeline.

Other agents' jobs call:  emit_change_event(db, org_id, kind, asset_ids)
  kind examples: "inventory.changed", "vulnerability.updated", "lifecycle.changed", "dependency.changed", "exploitation.updated"

Pipeline: affected assets -> reclassify hook -> reassess risks (append-only) -> flag invalidated recommendations/plans
-> notify -> audit. History is never overwritten. Nothing is ever submitted outside the platform.
"""
import hashlib
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.engines.monitoring.notify import notify
from app.jobs.celery_app import JobContext, create_job, enqueue, register
from app.models import Asset, AssetRelationship, AuditEvent, Report, SoftwareComponent, TreatmentOption

log = structlog.get_logger()

# Hook signature: (db, organisation_id, asset_ids) -> dict summary. The legacy-classification agent can register
# its recompute function here; if nothing is registered we try `app.engines.legacy_classification.reclassify_assets`.
ReclassifyHook = Callable[[Session, uuid.UUID, list[uuid.UUID]], dict]
_HOOKS: list[ReclassifyHook] = []


def register_reclassify_hook(fn: ReclassifyHook) -> None:
    if fn not in _HOOKS:
        _HOOKS.append(fn)


def _hooks() -> list[ReclassifyHook]:
    if _HOOKS:
        return list(_HOOKS)
    try:
        from app.engines import legacy_classification as lc
        fn = getattr(lc, "reclassify_assets", None)
        return [fn] if fn else []
    except Exception:  # noqa: BLE001
        return []


def affected_assets(db: Session, org: uuid.UUID, asset_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    """Changed assets + parents/components + direct dependency neighbours (1 hop)."""
    out = set(asset_ids)
    if not out:
        return []
    for a in db.scalars(select(Asset).where(Asset.organisation_id == org, Asset.id.in_(out))):
        if a.parent_asset_id:
            out.add(a.parent_asset_id)
    for c in db.scalars(select(SoftwareComponent).where(
            SoftwareComponent.organisation_id == org,
            (SoftwareComponent.asset_id.in_(asset_ids)) | (SoftwareComponent.host_or_app_asset_id.in_(asset_ids)))):
        out.add(c.asset_id)
        if c.host_or_app_asset_id:
            out.add(c.host_or_app_asset_id)
    for r in db.scalars(select(AssetRelationship).where(
            AssetRelationship.organisation_id == org, AssetRelationship.review_status != "rejected",
            (AssetRelationship.source_node_id.in_(asset_ids)) | (AssetRelationship.target_node_id.in_(asset_ids)))):
        for nt, nid in ((r.source_node_type, r.source_node_id), (r.target_node_type, r.target_node_id)):
            if nt == "asset":
                out.add(nid)
    existing = set(db.scalars(select(Asset.id).where(Asset.organisation_id == org, Asset.id.in_(out))))
    return sorted(existing)


def run_pipeline(db: Session, org: uuid.UUID, kind: str, asset_ids: list[uuid.UUID]) -> dict:
    from app.engines.risk_assessment.service import recalculate

    affected = affected_assets(db, org, asset_ids)
    result: dict = {"kind": kind, "changed_assets": len(asset_ids), "affected_assets": len(affected)}
    # 2. reclassify
    rc = []
    hooks = _hooks()
    for h in hooks:
        try:
            rc.append(h(db, org, affected) or {})
        except Exception as e:  # noqa: BLE001
            rc.append({"error": f"{type(e).__name__}: {e}"})
    result["reclassify"] = rc if hooks else "no reclassify hook registered; classifications not recomputed"
    # 3. reassess risks (append-only)
    rr = recalculate(db, org, asset_ids=affected, reason=f"change_event:{kind}")
    sc_ids = [uuid.UUID(i) for i in rr.pop("scenario_ids", [])]
    result["risk"] = rr
    # 4. flag potentially invalidated recommendations/plans (flag only; never delete or rewrite)
    flagged_opts = flagged_reports = 0
    if rr["assessments_appended"] and sc_ids:
        now = datetime.now(UTC).isoformat()
        flag = {"flagged_at": now, "reason": f"underlying observation changed ({kind}); risk reassessed - review before relying on this"}
        aff = {str(a) for a in affected}
        for o in db.scalars(select(TreatmentOption).where(
                TreatmentOption.organisation_id == org, TreatmentOption.status.in_(["proposed", "approved", "in_progress"]))):
            if (o.scenario_id in sc_ids) or (aff & set(o.asset_ids or [])):
                d = dict(o.details or {})
                d["possibly_outdated"] = flag
                o.details = d
                flag_modified(o, "details")
                flagged_opts += 1
        for r in db.scalars(select(Report).where(Report.organisation_id == org, Report.status != "superseded")):
            if "plan" in (r.report_type or ""):
                d = dict(r.data_freshness or {})
                d["possibly_outdated"] = flag
                r.data_freshness = d
                flag_modified(r, "data_freshness")
                flagged_reports += 1
        if flagged_opts or flagged_reports:
            notify(db, org, "plan.outdated", "Recommendations or plans may be outdated",
                   f"{flagged_opts} treatment option(s) and {flagged_reports} plan/report(s) flagged after '{kind}'. "
                   "Review them; nothing was changed automatically.", min_role="approver", dedupe_hours=6)
    result["flagged"] = {"treatment_options": flagged_opts, "plans": flagged_reports}
    db.add(AuditEvent(organisation_id=org, action="monitoring.change_event", detail=result))
    return result


def emit_change_event(db: Session, org_id: uuid.UUID, kind: str, asset_ids: list[uuid.UUID], *,
                      run_inline: bool = False) -> dict:
    """Public entry point for other modules. Creates a tracked job (or runs inline for tests/small cases)."""
    ids = [uuid.UUID(str(i)) for i in asset_ids]
    if run_inline:
        res = run_pipeline(db, org_id, kind, ids)
        db.flush()
        return res
    bucket = datetime.now(UTC).strftime("%Y%m%d%H%M")
    key = "chg:" + hashlib.sha256((kind + ",".join(sorted(map(str, ids))) + bucket).encode()).hexdigest()[:40]
    job = create_job(db, org_id, "monitoring.change_event", {"kind": kind, "asset_ids": [str(i) for i in ids]}, idempotency_key=key)
    try:
        enqueue(job)
    except Exception as e:  # noqa: BLE001  (broker unavailable: job stays queued, visible via /jobs)
        log.warning("monitoring.enqueue_failed", error=str(e), job=str(job.id))
    return {"job_id": str(job.id)}


@register("monitoring.change_event")
def _handler(ctx: JobContext) -> dict:
    p = ctx.params
    ctx.progress(0.1, "Reassessing affected assets")
    res = run_pipeline(ctx.db, ctx.organisation_id, p["kind"], [uuid.UUID(i) for i in p.get("asset_ids", [])])
    ctx.db.commit()
    return res
