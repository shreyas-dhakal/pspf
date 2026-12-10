from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import OrgContext, current_user, require_org
from app.models import AssessmentScope, AuditEvent, Organisation, OrganisationMembership, User

router = APIRouter()


class OrgIn(BaseModel):
    name: str


class ScopeIn(BaseModel):
    name: str
    description: str | None = None
    includes_sogs: bool = False


@router.post("", status_code=201)
def create_org(body: OrgIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org = Organisation(name=body.name, settings={})
    db.add(org)
    db.flush()
    db.add(OrganisationMembership(organisation_id=org.id, user_id=user.id, role="owner"))
    db.add(AuditEvent(organisation_id=org.id, actor_user_id=user.id, action="organisation.created",
                      target_type="organisation", target_id=org.id))
    db.commit()
    return {"id": str(org.id), "name": org.name}


@router.get("")
def list_orgs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Organisation, OrganisationMembership.role)
                      .join(OrganisationMembership, OrganisationMembership.organisation_id == Organisation.id)
                      .where(OrganisationMembership.user_id == user.id)).all()
    return [{"id": str(o.id), "name": o.name, "role": r} for o, r in rows]


@router.post("/scopes", status_code=201)
def create_scope(body: ScopeIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    s = AssessmentScope(organisation_id=ctx.organisation_id, name=body.name, description=body.description,
                        includes_sogs=body.includes_sogs)
    db.add(s)
    db.add(AuditEvent(organisation_id=ctx.organisation_id, actor_user_id=ctx.user.id, action="scope.created"))
    db.commit()
    return {"id": str(s.id), "name": s.name}


@router.get("/scopes")
def list_scopes(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    rows = db.scalars(select(AssessmentScope).where(AssessmentScope.organisation_id == ctx.organisation_id))
    return [{"id": str(s.id), "name": s.name, "description": s.description, "includes_sogs": s.includes_sogs} for s in rows]


@router.get("/members")
def list_members(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    """Members of the caller's organisation (for owner pickers). Only id, name, email and role are exposed."""
    rows = db.execute(select(User, OrganisationMembership.role)
                      .join(OrganisationMembership, OrganisationMembership.user_id == User.id)
                      .where(OrganisationMembership.organisation_id == ctx.organisation_id)
                      .order_by(User.display_name, User.email)).all()
    return [{"id": str(u.id), "email": u.email, "display_name": u.display_name, "role": r} for u, r in rows]
