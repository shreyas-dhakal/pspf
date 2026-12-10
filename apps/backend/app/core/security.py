"""Authentication, sessions and organisation-scoped RBAC. Every org-owned route MUST use `require_org`."""
import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.models import OrganisationMembership, User, UserSession

_ph = PasswordHasher()
ROLE_RANK = {"viewer": 0, "analyst": 1, "approver": 2, "admin": 3, "owner": 4}


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, pw)
    except VerifyMismatchError:
        return False


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(48)
    ttl = timedelta(minutes=get_settings().session_ttl_minutes)
    db.add(UserSession(user_id=user.id, token_hash=_hash_token(token), expires_at=datetime.now(UTC) + ttl))
    db.commit()
    return token


def current_user(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> User:
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")
    token = authorization[7:]
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == _hash_token(token)))
    if not sess or sess.revoked or sess.expires_at < datetime.now(UTC):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired session")
    user = db.get(User, sess.user_id)
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Inactive user")
    return user


@dataclass
class OrgContext:
    user: User
    organisation_id: uuid.UUID
    role: str


def require_org(min_role: str = "viewer"):
    """Dependency factory. Org id comes from the `X-Organisation-Id` header and is checked against membership.
    All queries on org-owned tables MUST filter by `ctx.organisation_id`."""

    def dep(
        x_organisation_id: str = Header(...),
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> OrgContext:
        try:
            org_id = uuid.UUID(x_organisation_id)
        except ValueError:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid organisation id")
        m = db.scalar(
            select(OrganisationMembership).where(
                OrganisationMembership.organisation_id == org_id, OrganisationMembership.user_id == user.id
            )
        )
        if not m:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not a member of this organisation")
        if ROLE_RANK.get(m.role, -1) < ROLE_RANK[min_role]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires role {min_role}")
        return OrgContext(user=user, organisation_id=org_id, role=m.role)

    return dep
