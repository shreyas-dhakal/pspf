import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import OrgContext, require_org
from app.engines.risk_assessment.apiutil import paginate, row
from app.models import Notification

router = APIRouter()


def _mine(ctx):
    return (Notification.organisation_id == ctx.organisation_id, Notification.user_id == ctx.user.id)


@router.get("")
def list_notifications(unread: bool = False, kind: str | None = None, page_no: int = Query(1, alias="page"), page_size: int = 50,
                       ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    q = select(Notification).where(*_mine(ctx)).order_by(Notification.created_at.desc())
    if unread:
        q = q.where(Notification.read_at.is_(None))
    if kind:
        q = q.where(Notification.kind == kind)
    return paginate(db, q, page_no, page_size, lambda r: row(r[0]))


@router.get("/unread-count")
def unread_count(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    return {"unread": db.scalar(select(func.count()).select_from(Notification).where(*_mine(ctx), Notification.read_at.is_(None)))}


@router.post("/read-all")
def read_all(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    r = db.execute(update(Notification).where(*_mine(ctx), Notification.read_at.is_(None)).values(read_at=datetime.now(UTC)))
    db.commit()
    return {"marked_read": r.rowcount}


@router.post("/{notification_id}/read")
def mark_read(notification_id: uuid.UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    n = db.scalar(select(Notification).where(Notification.id == notification_id, *_mine(ctx)))
    if not n:
        raise HTTPException(404, "Notification not found")
    n.read_at = n.read_at or datetime.now(UTC)
    db.commit()
    return row(n)


# Preferences live under /settings/notifications (same data); aliases here for convenience.
@router.get("/preferences")
def prefs(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    from app.api.v1.settings import get_prefs
    return get_prefs(ctx, db)


@router.put("/preferences")
def put_prefs(body: dict, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    from app.api.v1.settings import PrefsBody, put_prefs as _put
    return _put(PrefsBody.model_validate(body), ctx, db)
