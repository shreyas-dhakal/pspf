import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import OrgContext
from app.models import AuditEvent


def row(obj: Any, *, exclude: set[str] | None = None) -> dict:
    """Serialise a SQLAlchemy row to JSON-safe dict (uuid -> str)."""
    out = {}
    for c in obj.__table__.columns:
        if exclude and c.name in exclude:
            continue
        v = getattr(obj, c.name)
        out[c.name] = str(v) if isinstance(v, uuid.UUID) else v
    return out


def paginate(db: Session, stmt, page_no: int, page_size: int, convert) -> dict:
    page_size = max(1, min(page_size, 500))
    page_no = max(1, page_no)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    items = db.execute(stmt.limit(page_size).offset((page_no - 1) * page_size)).all()
    return {"items": [convert(i) for i in items], "total": total, "page": page_no, "page_size": page_size}


def audit(db: Session, ctx: OrgContext, action: str, target_type: str | None = None, target_id: uuid.UUID | None = None,
          detail: dict | None = None) -> None:
    db.add(AuditEvent(organisation_id=ctx.organisation_id, actor_user_id=ctx.user.id, action=action,
                      target_type=target_type, target_id=target_id, detail=detail))


def get_owned(db: Session, model, obj_id: uuid.UUID, ctx: OrgContext, what: str = "Record"):
    o = db.scalar(select(model).where(model.id == obj_id, model.organisation_id == ctx.organisation_id))
    if not o:
        raise HTTPException(404, f"{what} not found")
    return o
