"""Organisation settings: risk matrix/appetite/escalation, AI egress controls, retention, notification preferences.
Sensitive settings require admin/owner; every change writes an AuditEvent."""
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import case, delete, func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.ai.egress import ai_status
from app.core.db import get_db
from app.core.security import OrgContext, require_org
from app.engines.monitoring.notify import KINDS, user_prefs
from app.engines.risk_assessment.apiutil import audit
from app.engines.risk_assessment.config import RiskConfig, load_config, save_config
from app.models import AIUsageLog, Notification, Organisation

router = APIRouter()


def _org(db: Session, ctx: OrgContext) -> Organisation:
    return db.get(Organisation, ctx.organisation_id)


def _set(db: Session, ctx: OrgContext, key: str, value: dict) -> None:
    org = _org(db, ctx)
    s = dict(org.settings or {})
    s[key] = value
    org.settings = s
    flag_modified(org, "settings")


@router.get("")
def get_settings_all(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    org = _org(db, ctx)
    s = org.settings or {}
    return {"role": ctx.role, "risk": load_config(db, ctx.organisation_id).model_dump(mode="json"),
            "risk_matrix_version": load_config(db, ctx.organisation_id).version_label(),
            "ai": {**(s.get("ai") or {"external_transmission_enabled": False}), "status": ai_status(db, ctx.organisation_id)},
            "retention": s.get("retention") or {}, "notifications": {"mine": user_prefs(org, ctx.user.id), "kinds": KINDS}}


@router.get("/risk")
def get_risk(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    c = load_config(db, ctx.organisation_id)
    return {**c.model_dump(mode="json"), "version_label": c.version_label()}


@router.put("/risk")
def put_risk(body: dict, ctx: OrgContext = Depends(require_org("admin")), db: Session = Depends(get_db)):
    """Replace the risk configuration (matrix labels/definitions, thresholds, appetite, escalation rules, critical
    processes, acceptance authority). Validated; version is bumped automatically."""
    try:
        new = RiskConfig.model_validate({k: v for k, v in body.items() if k not in ("version", "version_label")})
    except ValidationError as e:
        raise HTTPException(422, e.errors(include_url=False, include_context=False))
    before = load_config(db, ctx.organisation_id)
    saved = save_config(db, ctx.organisation_id, new)
    audit(db, ctx, "settings.risk.update", "organisation", ctx.organisation_id,
          {"from_version": before.version_label(), "to_version": saved.version_label()})
    db.commit()
    return {**saved.model_dump(mode="json"), "version_label": saved.version_label(),
            "note": "Existing assessments keep their original matrix version; recalculate risks to apply."}


class AIBody(BaseModel):
    external_transmission_enabled: bool


@router.get("/ai")
def get_ai(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    return {"external_transmission_enabled": bool((_org(db, ctx).settings or {}).get("ai", {}).get("external_transmission_enabled", False)),
            "status": ai_status(db, ctx.organisation_id)}


@router.put("/ai")
def put_ai(body: AIBody, ctx: OrgContext = Depends(require_org("admin")), db: Session = Depends(get_db)):
    _set(db, ctx, "ai", {"external_transmission_enabled": body.external_transmission_enabled})
    audit(db, ctx, "settings.ai.update", "organisation", ctx.organisation_id, body.model_dump())
    db.commit()
    return get_ai(ctx, db)


@router.get("/ai/usage")
def ai_usage(days: int = 30, ctx: OrgContext = Depends(require_org("admin")), db: Session = Depends(get_db)):
    since = datetime.now(UTC) - timedelta(days=days)
    rows = db.execute(select(AIUsageLog.purpose, AIUsageLog.model, AIUsageLog.status, func.count(), func.sum(AIUsageLog.prompt_tokens),
                             func.sum(AIUsageLog.completion_tokens), func.sum(case((AIUsageLog.cache_hit.is_(True), 1), else_=0))).where(
        AIUsageLog.organisation_id == ctx.organisation_id, AIUsageLog.created_at >= since).group_by(
        AIUsageLog.purpose, AIUsageLog.model, AIUsageLog.status)).all()
    return {"days": days, "usage": [{"purpose": p, "model": m, "status": s, "calls": n, "prompt_tokens": int(pt or 0),
                                     "completion_tokens": int(ct or 0), "cache_hits": int(ch or 0)} for p, m, s, n, pt, ct, ch in rows]}


class RetentionBody(BaseModel):
    notifications_read_days: int | None = Field(default=None, ge=1, le=3650)
    ai_usage_log_days: int | None = Field(default=None, ge=1, le=3650)
    ai_cache_days: int | None = Field(default=None, ge=1, le=3650)


@router.get("/retention")
def get_retention(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    return (_org(db, ctx).settings or {}).get("retention") or {}


@router.put("/retention")
def put_retention(body: RetentionBody, ctx: OrgContext = Depends(require_org("admin")), db: Session = Depends(get_db)):
    _set(db, ctx, "retention", body.model_dump())
    audit(db, ctx, "settings.retention.update", "organisation", ctx.organisation_id, body.model_dump())
    db.commit()
    return body.model_dump()


@router.post("/retention/apply")
def apply_retention(dry_run: bool = True, ctx: OrgContext = Depends(require_org("admin")), db: Session = Depends(get_db)):
    """Applies configured retention to: read notifications, AI usage logs, cached AI responses. Evidence, assessments and
    audit events are never deleted by this endpoint (append-only history)."""
    cfg = (_org(db, ctx).settings or {}).get("retention") or {}
    now = datetime.now(UTC)
    res = {"dry_run": dry_run, "notifications": 0, "ai_usage_logs": 0, "ai_cache_files": 0}
    if cfg.get("notifications_read_days"):
        cut = now - timedelta(days=cfg["notifications_read_days"])
        w = (Notification.organisation_id == ctx.organisation_id, Notification.read_at.is_not(None), Notification.read_at < cut)
        res["notifications"] = db.scalar(select(func.count()).select_from(Notification).where(*w))
        if not dry_run:
            db.execute(delete(Notification).where(*w))
    if cfg.get("ai_usage_log_days"):
        cut = now - timedelta(days=cfg["ai_usage_log_days"])
        w = (AIUsageLog.organisation_id == ctx.organisation_id, AIUsageLog.created_at < cut)
        res["ai_usage_logs"] = db.scalar(select(func.count()).select_from(AIUsageLog).where(*w))
        if not dry_run:
            db.execute(delete(AIUsageLog).where(*w))
    if cfg.get("ai_cache_days"):
        from pathlib import Path

        from app.core.config import get_settings
        d = Path(get_settings().storage_root) / "ai_cache" / str(ctx.organisation_id)
        cut_ts = (now - timedelta(days=cfg["ai_cache_days"])).timestamp()
        for f in (d.glob("*.json") if d.is_dir() else []):
            if f.stat().st_mtime < cut_ts:
                res["ai_cache_files"] += 1
                if not dry_run:
                    f.unlink(missing_ok=True)
    if not dry_run:
        audit(db, ctx, "settings.retention.apply", "organisation", ctx.organisation_id, res)
        db.commit()
    return res


class PrefsBody(BaseModel):
    in_app: bool = True
    muted_kinds: list[str] = Field(default_factory=list)


@router.get("/notifications")
def get_prefs(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    return {"preferences": user_prefs(_org(db, ctx), ctx.user.id), "kinds": KINDS,
            "channels": {"in_app": True, "email": "not implemented"}}


@router.put("/notifications")
def put_prefs(body: PrefsBody, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    bad = [k for k in body.muted_kinds if k not in KINDS]
    if bad:
        raise HTTPException(422, f"Unknown notification kinds: {bad}")
    org = _org(db, ctx)
    n = dict((org.settings or {}).get("notifications") or {})
    users = dict(n.get("users") or {})
    users[str(ctx.user.id)] = body.model_dump()
    n["users"] = users
    _set(db, ctx, "notifications", n)
    audit(db, ctx, "settings.notifications.update", "user", ctx.user.id, body.model_dump())
    db.commit()
    return {"preferences": body.model_dump()}
