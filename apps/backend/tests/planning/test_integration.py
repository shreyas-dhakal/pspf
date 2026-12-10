from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.evidence import record_evidence
from app.engines.reporting.service import TITLES, gather
from app.jobs.celery_app import celery_app
from app.main import app
from app.models import (
    Asset,
    LegacyClassification,
    LifecycleRecord,
    PolicyFramework,
    PolicyRequirement,
    PolicyVersion,
    RequirementAssessment,
    RiskScenario,
)


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "storage_root", str(tmp_path))
    monkeypatch.setitem(celery_app.conf, "task_always_eager", True)
    return TestClient(app)


def organisation(client, name):
    credentials = {"email": f"{uuid4().hex}@example.com", "password": "test-only-password"}
    assert client.post("/api/v1/auth/register", json=credentials).status_code == 201
    session = client.post("/api/v1/auth/login", json=credentials).json()["access_token"]
    headers = {"Authorization": f"Bearer {session}"}
    result = client.post("/api/v1/organisations", headers=headers, json={"name": name})
    assert result.status_code == 201
    return {**headers, "X-Organisation-Id": result.json()["id"]}


def job_result(client, headers, response):
    assert response.status_code == 202, response.text
    return finished_job(client, headers, response.json()["job_id"])


def finished_job(client, headers, job):
    response = client.get(f"/api/v1/jobs/{job}", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "succeeded", data
    return data["result"]


def test_scoped_planning_and_approved_report(client):
    a = organisation(client, "Planning organisation")
    b = organisation(client, "Separate organisation")
    org = UUID(a["X-Organisation-Id"])
    other = UUID(b["X-Organisation-Id"])
    scope = client.post("/api/v1/organisations/scopes", headers=a, json={"name": "Service scope"}).json()["id"]
    scope_id = UUID(scope)
    with SessionLocal() as db:
        public = Asset(organisation_id=org, scope_id=scope_id, name="Public service", asset_type="application",
                       canonical_key="test:public", external_exposure="public", deployment_state="observed_deployed")
        db_asset = Asset(organisation_id=org, scope_id=scope_id, name="Service database", asset_type="database",
                         canonical_key="test:db")
        secret = Asset(organisation_id=other, name="Private data", asset_type="application",
                       canonical_key="test:private")
        db.add_all([public, db_asset, secret])
        db.flush()
        risk = RiskScenario(organisation_id=org, scope_id=scope_id, title="Public service exposure",
                            threat_event="Unauthorised access", affected_asset_ids=[str(public.id)])
        db.add_all([
            risk,
            LegacyClassification(organisation_id=org, asset_id=public.id, state="confirmed_legacy", criteria={}),
            LifecycleRecord(organisation_id=org, asset_id=public.id, state="eol"),
        ])
        ev = record_evidence(db, organisation_id=org, scope_id=scope_id, source_type="manual",
                             source_identifier="engineering estimate", collector="test",
                             content={"effort": [1, 2, 3], "cost": [50, 75, 100], "duration": 1})
        db.commit()
        public_id, db_id, secret_id, risk_id, ev_id = map(str, (public.id, db_asset.id, secret.id, risk.id, ev.id))

    edge_input = {"source_node_id": public_id, "target_node_id": db_id, "rel_type": "DEPENDS_ON",
                  "justification": "Service registry records this dependency"}
    edge = client.post("/api/v1/relationships", headers=a, json=edge_input)
    assert edge.status_code == 201, edge.text
    edge_id = edge.json()["id"]
    assert client.get(f"/api/v1/relationships/{edge_id}", headers=b).status_code == 404
    assert client.post("/api/v1/relationships", headers=a, json={
        **edge_input, "target_node_id": secret_id,
    }).status_code == 404
    impact = client.get(f"/api/v1/graph/nodes/{db_id}/blast-radius", headers=a).json()
    assert impact["affected_systems"] == [public_id]
    assert impact["edges"][0]["evidence_ids"]
    assert client.get(f"/api/v1/graph/nodes/{db_id}/blast-radius", headers=b).status_code == 404

    generated = job_result(client, a, client.post("/api/v1/treatments/generate", headers=a,
                                                   json={"scenario_id": risk_id}))
    options = client.get("/api/v1/treatments", headers=a, params={"asset_id": public_id}).json()["items"]
    isolation = next(option for option in options if option["kind"] == "isolate")
    isolation_id = isolation["id"]
    assert isolation_id in generated["option_ids"]
    assert client.get(f"/api/v1/treatments/{isolation_id}", headers=b).status_code == 404
    changes = {"effort_low": 1, "effort_expected": 2, "effort_high": 3,
               "cost_low": 50, "cost_expected": 75, "cost_high": 100, "duration_weeks": 1,
               "expected_risk_reduction": 5, "estimate_evidence_ids": [ev_id]}
    assert client.patch(f"/api/v1/treatments/{isolation_id}", headers=a, json=changes).status_code == 200
    reviewed = client.post(f"/api/v1/treatments/{isolation_id}/review", headers=a,
                           json={"decision": "approved", "comment": "Test approval"})
    assert reviewed.status_code == 200, reviewed.text
    actions = client.get(f"/api/v1/treatments/{isolation_id}/actions", headers=a).json()["items"]
    action_path = f"/api/v1/treatments/{isolation_id}/actions/{actions[0]['id']}"
    uploaded = client.post(f"{action_path}/evidence", headers=a,
                           files={"file": ("test.txt", b"verification evidence", "text/plain")})
    assert uploaded.status_code == 201, uploaded.text
    target = client.post("/api/v1/targets", headers=a, json={
        "kind": "confirmed_legacy", "scope_id": scope, "target_value": 1,
    })
    assert target.status_code == 201
    target_id = target.json()["id"]
    assert target.json()["baseline_snapshot"]["indicators"]["confirmed_legacy_assets"] == 1
    rules = {"budget": 100, "capacity": 4, "horizon_weeks": 4, "max_concurrent": 1}
    solved = job_result(client, a, client.post("/api/v1/roadmaps/optimise", headers=a, json={
        "name": "Exposure plan", "scope_id": scope, "constraints": rules,
    }))
    roadmap_id = solved["roadmaps"]["expected"]
    roadmap = client.get(f"/api/v1/roadmaps/{roadmap_id}", headers=a).json()
    assert roadmap["solver_result"]["risk_reduction"] == 5
    assert roadmap["solver_result"]["legacy_reduction"] == 0
    assert len(roadmap["milestones"]) == 1
    assert client.get(f"/api/v1/roadmaps/{roadmap_id}", headers=b).status_code == 404
    feasibility = job_result(client, a, client.post(f"/api/v1/targets/{target_id}/feasibility",
                                                     headers=a, json=rules))
    result = client.get(f"/api/v1/roadmaps/{feasibility['roadmap_id']}", headers=a).json()["solver_result"]
    assert result["status"] == "INFEASIBLE"
    tracked = client.patch(action_path, headers=a, json={"status": "verified"})
    assert tracked.status_code == 200, tracked.text

    generated_report = job_result(client, a, client.post("/api/v1/reports/generate", headers=a, json={
        "report_type": "risk_management_plan", "scope_id": scope,
    }))
    report_id = generated_report["report_id"]
    assert client.get(f"/api/v1/reports/{report_id}", headers=b).status_code == 404
    revision = client.patch(f"/api/v1/reports/{report_id}", headers=a, json={
        "title": "Reviewed service plan", "change_summary": "Clarified the title",
    })
    assert revision.status_code == 201, revision.text
    new_id = revision.json()["id"]
    assert revision.json()["version"] == 2
    assert client.get(f"/api/v1/reports/{new_id}/download/pdf", headers=a).status_code == 409
    assert client.post(f"/api/v1/reports/{new_id}/submit", headers=a,
                       json={"comment": "Ready for review"}).status_code == 200
    approved = client.post(f"/api/v1/reports/{new_id}/approve", headers=a, json={"comment": "Approved for export"})
    assert approved.status_code == 200, approved.text
    assert finished_job(client, a, approved.json()["export_job_id"])["formats"] == ["csv", "json", "pdf"]
    pdf = client.get(f"/api/v1/reports/{new_id}/download", headers=a, params={"format": "pdf"})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert client.get(f"/api/v1/reports/{new_id}/download/pdf", headers=b).status_code == 404

    with SessionLocal() as db:
        from sqlalchemy import select

        asset = db.scalar(select(Asset).where(Asset.id == UUID(public_id), Asset.organisation_id == org))
        asset.status = "retired"
        db.commit()
    progress = client.get(f"/api/v1/targets/{target_id}", headers=a).json()
    assert progress["baseline_snapshot"]["indicators"]["confirmed_legacy_assets"] == 1
    assert progress["progress"]["recorded_reductions"] == 1
    completed = job_result(client, a, client.post(f"/api/v1/targets/{target_id}/feasibility",
                                                   headers=a, json=rules))
    completed_plan = client.get(f"/api/v1/roadmaps/{completed['roadmap_id']}", headers=a).json()["solver_result"]
    assert completed_plan["status"] == "OPTIMAL"
    assert completed_plan["target_progress"][target_id]["additional_reductions_required"] == 0


def test_all_report_types_have_metadata(client):
    headers = organisation(client, "Report coverage organisation")
    with SessionLocal() as db:
        for kind in TITLES:
            content, _, _ = gather(db, UUID(headers["X-Organisation-Id"]), None, kind, None)
            assert content["header"]["organisation"] == "Report coverage organisation"
            assert {"scope", "generation_date", "policy_framework_version", "assessment_status",
                    "approval_status", "data_freshness", "evidence_references",
                    "assumptions_and_unknowns"} <= content["header"].keys()
            assert content["sections"]


def test_scoped_report_counts_current_policy_assessments_from_refresh(client):
    headers = organisation(client, "Report policy scope")
    org = UUID(headers["X-Organisation-Id"])
    scope = client.post("/api/v1/organisations/scopes", headers=headers, json={"name": "Service"}).json()["id"]
    other_scope = client.post("/api/v1/organisations/scopes", headers=headers, json={"name": "Other"}).json()["id"]
    refreshed = client.post("/api/v1/policies/assessments/refresh", headers=headers)
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["changed"]
    with SessionLocal() as db:
        version = db.scalar(select(PolicyVersion).join(PolicyFramework).where(
            PolicyFramework.key == "pspf-direction-002-2026", PolicyVersion.is_current.is_(True),
        ))
        assessments = select(RequirementAssessment).join(PolicyRequirement).where(
            RequirementAssessment.organisation_id == org, PolicyRequirement.policy_version_id == version.id,
            RequirementAssessment.is_current.is_(True), RequirementAssessment.scope_id.is_(None),
        )
        expected = db.scalar(select(func.count()).select_from(assessments.subquery()))
        requirement_id = db.scalar(assessments.with_only_columns(RequirementAssessment.requirement_id).limit(1))
        db.add_all([
            RequirementAssessment(organisation_id=org, requirement_id=requirement_id, scope_id=UUID(scope),
                                  status="in_progress", is_current=True),
            RequirementAssessment(organisation_id=org, requirement_id=requirement_id, scope_id=UUID(scope),
                                  status="not_applicable", is_current=False),
            RequirementAssessment(organisation_id=org, requirement_id=requirement_id, scope_id=UUID(other_scope),
                                  status="not_applicable", is_current=True),
        ])
        db.commit()
        version_id = str(version.id)
    assert expected > 1
    result = job_result(client, headers, client.post("/api/v1/reports/generate", headers=headers, json={
        "scope_id": scope, "report_type": "regulatory_evidence_matrix",
    }))
    response = client.get(f"/api/v1/reports/{result['report_id']}", headers=headers)
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["policy_version_id"] == version_id
    header = report["content"]["header"]
    assert header["assessment_status"]["regulatory_assessments"] == expected
    assert header["policy_framework_version"][0]["framework"].startswith("PSPF Direction 002-2026")
    assert header["policy_framework_version"][0]["source_urls"]
    matrix = next(item for item in report["content"]["sections"] if item["title"] == "Requirement and evidence matrix")
    assert sum(row["scope_id"] == scope and row["assessment_status"] == "in_progress" for row in matrix["rows"]) == 1
    assert all(row["scope_id"] != other_scope for row in matrix["rows"])
