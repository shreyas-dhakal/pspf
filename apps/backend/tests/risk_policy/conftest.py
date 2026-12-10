import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.db import SessionLocal, engine
from app.core.security import create_session, hash_password
from app.main import app
from app.models import (
    Asset, Organisation, OrganisationMembership, User, VulnerabilityFinding, VulnerabilityRecord, LifecycleRecord,
)


def _db_up() -> bool:
    try:
        with engine.connect() as c:
            c.execute(text("select 1"))
        return True
    except Exception:  # noqa: BLE001
        return False


def pytest_collection_modifyitems(config, items):
    if not _db_up():
        skip = pytest.mark.skip(reason="PostgreSQL not reachable (set DATABASE_URL)")
        for it in items:
            if "risk_policy" in str(it.fspath) and "pure" not in it.keywords:
                it.add_marker(skip)


@pytest.fixture
def db():
    with SessionLocal() as s:
        yield s


@pytest.fixture
def client():
    return TestClient(app)


class Ctx:
    def __init__(self, db, org_id):
        self.db, self.org_id = db, org_id

    def user(self, role="analyst"):
        u = User(email=f"{uuid.uuid4().hex[:10]}@example.test", password_hash=hash_password("x" * 14), display_name="t")
        self.db.add(u)
        self.db.flush()
        self.db.add(OrganisationMembership(organisation_id=self.org_id, user_id=u.id, role=role))
        self.db.commit()
        tok = create_session(self.db, u)
        return {"Authorization": f"Bearer {tok}", "X-Organisation-Id": str(self.org_id)}, u

    def asset(self, name="app1", **kw):
        a = Asset(organisation_id=self.org_id, asset_type=kw.pop("asset_type", "application"), name=name,
                  canonical_key=f"{name}-{uuid.uuid4().hex[:6]}", **kw)
        self.db.add(a)
        self.db.commit()
        return a

    def finding(self, asset, *, cvss=9.8, kev=False, epss=None, conf="high", vid=None):
        v = VulnerabilityRecord(primary_id=vid or f"CVE-T-{uuid.uuid4().hex[:8]}", cvss_score=cvss, kev_listed=kev, epss_score=epss,
                                severity="critical" if cvss >= 9 else "high")
        self.db.add(v)
        self.db.flush()
        f = VulnerabilityFinding(organisation_id=self.org_id, asset_id=asset.id, vulnerability_id=v.id, match_confidence=conf, status="open")
        self.db.add(f)
        self.db.commit()
        return f, v

    def lifecycle(self, asset, state):
        self.db.add(LifecycleRecord(organisation_id=self.org_id, asset_id=asset.id, state=state, is_current=True))
        self.db.commit()


@pytest.fixture
def org(db):
    o = Organisation(name=f"org-{uuid.uuid4().hex[:6]}")
    db.add(o)
    db.commit()
    return Ctx(db, o.id)


@pytest.fixture
def org2(db):
    o = Organisation(name=f"org-{uuid.uuid4().hex[:6]}")
    db.add(o)
    db.commit()
    return Ctx(db, o.id)


def pytest_configure(config):
    config.addinivalue_line("markers", "pure: test needs no database")
