from fastapi import APIRouter
from sqlalchemy import text

from app.core.db import engine

router = APIRouter()


@router.get("")
def health():
    with engine.connect() as c:
        c.execute(text("select 1"))
    return {"status": "ok"}
