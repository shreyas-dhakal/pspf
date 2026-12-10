import uuid

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _user():
    email = f"{uuid.uuid4().hex[:8]}@example.com"
    pw = "correct-horse-battery"
    assert client.post("/api/v1/auth/register", json={"email": email, "password": pw}).status_code == 201
    tok = client.post("/api/v1/auth/login", json={"email": email, "password": pw}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_org_isolation():
    a, b = _user(), _user()
    org_a = client.post("/api/v1/organisations", json={"name": "A"}, headers=a).json()["id"]
    client.post("/api/v1/organisations/scopes", json={"name": "s"}, headers={**a, "X-Organisation-Id": org_a})
    # user B cannot access org A
    r = client.get("/api/v1/organisations/scopes", headers={**b, "X-Organisation-Id": org_a})
    assert r.status_code == 403
    # user A can
    assert len(client.get("/api/v1/organisations/scopes", headers={**a, "X-Organisation-Id": org_a}).json()) == 1


def test_requires_auth():
    assert client.get("/api/v1/organisations").status_code == 401


def test_members_only_own_org():
    a, b = _user(), _user()
    org_a = client.post("/api/v1/organisations", json={"name": "A"}, headers=a).json()["id"]
    org_b = client.post("/api/v1/organisations", json={"name": "B"}, headers=b).json()["id"]
    assert len(client.get("/api/v1/organisations/members", headers={**a, "X-Organisation-Id": org_a}).json()) == 1
    assert client.get("/api/v1/organisations/members", headers={**a, "X-Organisation-Id": org_b}).status_code == 403
