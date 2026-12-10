from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import create_session, current_user, hash_password, verify_password
from app.models import OrganisationMembership, User

router = APIRouter()


class Credentials(BaseModel):
    email: EmailStr
    password: str


class RegisterIn(Credentials):
    display_name: str = ""


@router.post("/register", status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if len(body.password) < 12:
        raise HTTPException(422, "Password must be at least 12 characters")
    if db.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    user = User(email=body.email.lower(), password_hash=hash_password(body.password), display_name=body.display_name)
    db.add(user)
    db.commit()
    return {"id": str(user.id), "email": user.email}


@router.post("/login")
def login(body: Credentials, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    return {"access_token": create_session(db, user), "token_type": "bearer"}


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    memberships = db.scalars(select(OrganisationMembership).where(OrganisationMembership.user_id == user.id)).all()
    return {"id": str(user.id), "email": user.email, "display_name": user.display_name,
            "memberships": [{"organisation_id": str(m.organisation_id), "role": m.role} for m in memberships]}
