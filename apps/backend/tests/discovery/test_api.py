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


def test_repository_snapshot_with_missing_scanner_databases(org, monkeypatch, tmp_path):
    import io
    import shutil
    from zipfile import ZipFile

    from app.collectors import tools
    from app.core.config import get_settings
    from app.jobs.celery_app import celery_app

    if not all(shutil.which(tool) for tool in ("syft", "grype", "trivy")):
        pytest.skip("requires real Syft, Grype and Trivy binaries")
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_root", str(tmp_path))
    monkeypatch.setattr(settings, "scanner_timeout_seconds", 8)
    monkeypatch.setenv("GRYPE_DB_CACHE_DIR", str(tmp_path / "empty-grype"))
    monkeypatch.setenv("TRIVY_CACHE_DIR", str(tmp_path / "empty-trivy"))
    monkeypatch.setattr(celery_app.conf, "broker_url", "memory://")
    monkeypatch.setattr(celery_app.conf, "result_backend", "cache+memory://")

    proxy = tools.connect_proxy
    monkeypatch.setattr(tools, "connect_proxy", lambda hosts, *args: proxy(set(), *args))
    scanner = tools.scanner
    commands = []

    def run_scanner(command, *args, **kwargs):
        commands.append(command)
        return scanner(command, *args, **kwargs)

    monkeypatch.setattr(tools, "scanner", run_scanner)
    archive = io.BytesIO()
    with ZipFile(archive, "w") as output:
        output.writestr("requirements.txt", "django==3.2.24\n")
    queued = client.post("/api/v1/imports", headers=org, data={"kind": "repo_zip"},
                         files={"file": ("repository.zip", archive.getvalue(), "application/zip")})
    result = run_queued(queued)
    assert result["asset_count"] >= 2
    assert result["vulnerability_coverage"] == "unassessed"
    assert result["finding_count"] is None
    assert set(result["scanner_errors"]) == {"grype", "trivy"}
    assert all("database" in error.lower() for error in result["scanner_errors"].values())
    assert result["warnings"]
    assert any(command[1:3] == ["db", "status"] for command in commands)
    assert any(command[1:3] == ["db", "update"] for command in commands)
    assert any("--download-db-only" in command for command in commands)
    assert not any(any(arg.startswith("sbom:") or arg == "sbom" for arg in command) for command in commands)
    snapshot_id = result["snapshot_id"]
    for endpoint in (f"/scans/{snapshot_id}", f"/scans/{snapshot_id}/diff",
                     f"/vulnerabilities/snapshots/{snapshot_id}/diff"):
        response = client.get(f"/api/v1{endpoint}", headers=org)
        assert response.status_code == 200
        assert response.json()["vulnerability_coverage"] == "unassessed"
        assert response.json()["scanner_errors"] == result["scanner_errors"]
    item = client.get("/api/v1/scans", headers=org).json()["items"][0]
    assert item["vulnerability_coverage"] == "unassessed"
    assert item["finding_count"] is None
    job = client.get(f"/api/v1/jobs/{queued.json()['job_id']}", headers=org).json()
    assert "unassessed" in job["message"].lower()


def test_sync_rechecks_grype_database_even_when_freshness_is_current(monkeypatch, tmp_path):
    import shutil
    from datetime import UTC, datetime

    from sqlalchemy import select

    from app.collectors import tools
    from app.core.config import get_settings
    from app.jobs import sync_intelligence
    from app.models import SourceFreshness

    if not shutil.which("grype"):
        pytest.skip("requires the real Grype binary")
    monkeypatch.setenv("GRYPE_DB_CACHE_DIR", str(tmp_path / "empty-grype"))
    monkeypatch.setattr(get_settings(), "scanner_timeout_seconds", 8)
    monkeypatch.setattr(sync_intelligence, "refresh_lifecycle_catalogue", lambda db, force: {})
    feed_update = sync_intelligence.feed_update
    monkeypatch.setattr(sync_intelligence, "feed_update",
                        lambda db, source, operation, **kwargs: feed_update(db, source, operation, **kwargs)
                        if source == "grype_db" else {})
    proxy = tools.connect_proxy
    monkeypatch.setattr(tools, "connect_proxy", lambda hosts, *args: proxy(set(), *args))
    scanner = tools.scanner
    commands = []

    def run_scanner(command, *args, **kwargs):
        commands.append(command)
        return scanner(command, *args, **kwargs)

    monkeypatch.setattr(tools, "scanner", run_scanner)
    with SessionLocal() as db:
        prior = db.scalar(select(SourceFreshness).where(SourceFreshness.source == "grype_db"))
        before = (prior.status, prior.last_success_at, prior.last_attempt_at, prior.detail) if prior else None
        if prior is None:
            prior = SourceFreshness(source="grype_db")
            db.add(prior)
        prior.status = "fresh"
        prior.last_success_at = datetime.now(UTC)
        db.commit()
    try:
        result = sync_intelligence.sync_intelligence(enqueue_orgs=False)["grype_db"]
        assert result["status"] == "error"
        assert not result.get("cached")
        assert [command[1:3] for command in commands] == [["db", "status"], ["db", "update"]]
    finally:
        with SessionLocal() as db:
            row = db.scalar(select(SourceFreshness).where(SourceFreshness.source == "grype_db"))
            if before is None:
                db.delete(row)
            else:
                row.status, row.last_success_at, row.last_attempt_at, row.detail = before
            db.commit()
