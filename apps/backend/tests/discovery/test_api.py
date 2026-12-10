import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.db import SessionLocal
from app.jobs.celery_app import run_job
from app.main import app
from app.models import Job

client = TestClient(app)


def new_org():
    password = "discovery-integration-password"
    email = f"{uuid.uuid4().hex}@example.com"
    assert client.post("/api/v1/auth/register", json={"email": email, "password": password}).status_code == 201
    login = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    token = {"Authorization": f"Bearer {login.json()['access_token']}"}
    org = client.post("/api/v1/organisations", json={"name": "Discovery integration"}, headers=token)
    return {**token, "X-Organisation-Id": org.json()["id"]}


@pytest.fixture
def org():
    return new_org()


def run_queued(result):
    assert result.status_code == 202, result.text
    job_id = result.json()["job_id"]
    run_job.apply(args=[job_id], throw=True)
    with SessionLocal() as db:
        job = db.get(Job, uuid.UUID(job_id))
        assert job.status == "succeeded", job.error
        return job.result


def test_manual_inventory_and_org_isolation(org):
    other = new_org()
    first = client.post("/api/v1/assets", headers=org, json={
        "name": "Example inventory", "asset_type": "application", "deployment_id": "deployment-a"})
    assert first.status_code == 201, first.text
    asset_id = first.json()["id"]
    for endpoint in ("", "/components", "/lifecycle", "/vulnerabilities", "/history"):
        assert client.get(f"/api/v1/assets/{asset_id}{endpoint}", headers=other).status_code == 404
    application = client.get("/api/v1/applications", headers=org).json()["items"][0]
    assert application["asset_id"] == asset_id
    assert client.get(f"/api/v1/applications/{application['id']}", headers=other).status_code == 404
    assert client.get("/api/v1/assets", headers=other).json()["total"] == 0
    assert client.get("/api/v1/legacy/summary", headers=other).json()["unassessed"] == 0
    assert client.post("/api/v1/lifecycle/sync", headers=other, json={"asset_id": asset_id}).status_code == 404
    assert client.post("/api/v1/legacy/recompute", headers=other, json={"asset_id": asset_id}).status_code == 404
    assert client.post("/api/v1/vulnerabilities/sync", headers=other, json={"asset_id": asset_id}).status_code == 404
    assert client.get("/api/v1/imports/templates/inventory.csv", headers=org).status_code == 200


def test_inventory_snapshots_preserve_deployments_and_tenant_scope(org, monkeypatch, tmp_path):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "storage_root", str(tmp_path))
    from app.jobs.celery_app import celery_app
    monkeypatch.setattr(celery_app.conf, "broker_url", "memory://")
    monkeypatch.setattr(celery_app.conf, "result_backend", "cache+memory://")

    def upload(content):
        return client.post("/api/v1/imports", headers=org, data={"kind": "csv", "source_key": "test-inventory"},
                           files={"file": ("inventory.csv", content, "text/csv")})

    csv = b"name,asset_type,deployment_id,version\nPython,runtime,instance-a,3.12\nPython,runtime,instance-b,3.12\n"
    first = run_queued(upload(csv))
    assert first["asset_count"] == 2
    second = run_queued(upload(csv.replace(b"instance-b,3.12", b"instance-b,3.13")))
    assert second["asset_count"] == 2
    delta = client.get(f"/api/v1/scans/{second['snapshot_id']}/diff", headers=org).json()
    assert delta["previous_snapshot_id"] == first["snapshot_id"]
    assert len(delta["inventory_changes"]["new"]) == len(delta["inventory_changes"]["resolved"]) == 1
    other = new_org()
    assert client.get(f"/api/v1/scans/{first['snapshot_id']}", headers=other).status_code == 404
    assert client.get(f"/api/v1/vulnerabilities/snapshots/{first['snapshot_id']}/diff", headers=other).status_code == 404
    assert len(list(tmp_path.glob("discovery/*/*"))) == 0
