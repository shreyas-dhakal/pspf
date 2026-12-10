from app.engines.policy.service import refresh_from_platform
from app.jobs.celery_app import JobContext, register


@register("policy.refresh_evidence")
def refresh(ctx: JobContext) -> dict:
    res = refresh_from_platform(ctx.db, ctx.organisation_id)
    ctx.db.commit()
    return res
