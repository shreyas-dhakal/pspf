import uuid

from app.jobs.celery_app import JobContext, register
from app.engines.risk_assessment.service import recalculate


@register("risk.recalculate")
def risk_recalculate(ctx: JobContext) -> dict:
    p = ctx.params
    ctx.progress(0.05, "Recalculating risks")
    res = recalculate(ctx.db, ctx.organisation_id,
                      scenario_ids=[uuid.UUID(i) for i in p.get("scenario_ids", [])] or None,
                      asset_ids=[uuid.UUID(i) for i in p.get("asset_ids", [])] or None,
                      reason=p.get("reason", "recalculation"), force=bool(p.get("force")))
    ctx.db.commit()
    res.pop("scenario_ids", None)
    return res
