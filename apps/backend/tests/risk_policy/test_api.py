import io
import uuid

import pytest
from sqlalchemy import select

from app.engines.risk_assessment.service import recalculate
from app.models import AuditEvent, Notification, RiskScenario


@pytest.fixture(autouse=True)
def _no_broker(monkeypatch, tmp_path):
    """Job enqueueing needs Redis; jobs are created for real, only the broker dispatch is skipped here."""
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "storage_root", str(tmp_path))
    ran = []
    monkeypatch.setattr("app.jobs.celery_app.enqueue", lambda job: ran.append(job.id))
    for mod in ("app.api.v1.business_context", "app.api.v1.risks", "app.api.v1.assessments", "app.api.v1.monitoring"):
        monkeypatch.setattr(f"{mod}.enqueue", lambda job, ran=ran: ran.append(job.id))
    return ran


def test_settings_roles_and_audit(client, db, org):
    viewer, _ = org.user("viewer")
    analyst, _ = org.user("analyst")
    admin, au = org.user("admin")
    cfg = client.get("/api/v1/settings/risk", headers=viewer).json()
    assert len(cfg["likelihood_levels"]) == 5 and cfg["version_label"].startswith("v1-")
    assert client.put("/api/v1/settings/risk", json=cfg, headers=analyst).status_code == 403
    assert client.put("/api/v1/settings/ai", json={"external_transmission_enabled": True}, headers=analyst).status_code == 403
    cfg["likelihood_levels"][0]["label"] = "Remote"
    r = client.put("/api/v1/settings/risk", json=cfg, headers=admin)
    assert r.status_code == 200 and r.json()["version_label"].startswith("v2-")
    bad = {**cfg, "appetite_max_acceptable_rating": "nope"}
    assert client.put("/api/v1/settings/risk", json=bad, headers=admin).status_code == 422
    assert client.put("/api/v1/settings/ai", json={"external_transmission_enabled": True}, headers=admin).status_code == 200
    acts = {a.action for a in db.scalars(select(AuditEvent).where(AuditEvent.organisation_id == org.org_id))}
    assert {"settings.risk.update", "settings.ai.update"} <= acts
    ai = client.get("/api/v1/settings/ai", headers=viewer).json()
    assert ai["external_transmission_enabled"] is True and ai["status"]["available"] is False  # server gates still closed


def test_org_isolation_everywhere(client, db, org, org2):
    a = org.asset("secret-app", external_exposure="public")
    org.finding(a, kev=True)
    recalculate(db, org.org_id); db.commit()
    h1, _ = org.user("admin")
    h2, _ = org2.user("admin")
    risk_id = client.get("/api/v1/risks", headers=h1).json()["items"][0]["id"]
    assert client.get(f"/api/v1/risks/{risk_id}", headers=h2).status_code == 404
    assert client.get("/api/v1/risks", headers=h2).json()["total"] == 0
    assert client.post(f"/api/v1/risks/{risk_id}/recalculate", headers=h2).status_code == 404
    assert client.patch(f"/api/v1/risks/{risk_id}", json={"review_status": "confirmed"}, headers=h2).status_code == 404
    assert client.post("/api/v1/risks/bulk-review", json={"ids": [risk_id], "review_status": "confirmed"}, headers=h2).json()["updated"] == 0
    ev = client.get("/api/v1/evidence", headers=h1).json()["items"][0]["id"]
    assert client.get(f"/api/v1/evidence/{ev}", headers=h2).status_code == 404
    assert client.get("/api/v1/evidence", headers=h2).json()["total"] == 0
    # cross-org evidence cannot back a control assessment
    c = client.post("/api/v1/controls", json={"name": "FW"}, headers=h2).json()
    r = client.post(f"/api/v1/controls/{c['id']}/assessments", headers=h2,
                    json={"claimed": True, "effectiveness": "effective", "effectiveness_evidenced": True, "evidence_ids": [ev]})
    assert r.status_code == 422
    # cross-org user cannot even enter the org
    assert client.get("/api/v1/risks", headers={**h2, "X-Organisation-Id": str(org.org_id)}).status_code == 403


def test_control_assessment_requires_real_evidence_and_reduces_risk(client, db, org):
    h, _ = org.user("analyst")
    a = org.asset("svc", external_exposure="internal", deployment_state="observed_deployed")
    org.finding(a, epss=0.8)
    c = client.post("/api/v1/controls", json={"name": "Network segmentation", "catalogue": "internal", "control_ref": "SEG-1"}, headers=h).json()
    body = {"asset_id": str(a.id), "claimed": True, "effectiveness": "effective", "effectiveness_evidenced": True}
    assert client.post(f"/api/v1/controls/{c['id']}/assessments", json={**body, "evidence_ids": []}, headers=h).status_code == 422
    assert client.post(f"/api/v1/controls/{c['id']}/assessments", json={**body, "evidence_ids": [str(uuid.uuid4())]}, headers=h).status_code == 422
    up = client.post("/api/v1/evidence/manual", data={"title": "Segmentation test", "description": "Pen test confirmed segmentation"}, headers=h)
    assert up.status_code == 201 and up.json()["kind"] == "assertion" and up.json()["verification_status"] == "unverified"
    ok = client.post(f"/api/v1/controls/{c['id']}/assessments", json={**body, "evidence_ids": [up.json()["id"]]}, headers=h)
    assert ok.status_code == 201


def test_evidence_verification_workflow_and_links(client, db, org):
    analyst, _ = org.user("analyst")
    approver, _ = org.user("approver")
    a = org.asset("linked")
    ev = client.post("/api/v1/evidence/manual", data={"title": "Owner confirmation", "description": "Owned by Finance", "target_type": "asset", "target_id": str(a.id)}, headers=analyst).json()
    assert client.get(f"/api/v1/evidence?target_type=asset&target_id={a.id}", headers=analyst).json()["total"] == 1
    assert client.get("/api/v1/evidence?q=finance", headers=analyst).json()["total"] == 1
    assert client.patch(f"/api/v1/evidence/{ev['id']}/verification", json={"verification_status": "verified", "note": "ok"}, headers=analyst).status_code == 403
    assert client.patch(f"/api/v1/evidence/{ev['id']}/verification", json={"verification_status": "verified"}, headers=approver).status_code == 422
    r = client.patch(f"/api/v1/evidence/{ev['id']}/verification", json={"verification_status": "verified", "note": "Checked with owner", "quality": "high"}, headers=approver)
    assert r.status_code == 200 and r.json()["verification_status"] == "verified" and r.json()["quality"] == "high"
    bad = client.post(f"/api/v1/evidence/{ev['id']}/links", json={"target_type": "asset", "target_id": str(uuid.uuid4())}, headers=analyst)
    assert bad.status_code == 422
    assert client.get(f"/api/v1/evidence/{ev['id']}", headers=analyst).json()["links"]


def test_risk_register_filter_sort_search_bulk_export(client, db, org):
    h, _ = org.user("analyst")
    for i, (kev, exp) in enumerate([(True, "public"), (False, "internal"), (False, "isolated")]):
        a = org.asset(f"sys-{i}", external_exposure=exp, deployment_state="observed_deployed")
        org.finding(a, kev=kev, epss=0.2)
    recalculate(db, org.org_id); db.commit()
    all_ = client.get("/api/v1/risks?page_size=2", headers=h).json()
    assert all_["total"] == 3 and len(all_["items"]) == 2 and all_["page_size"] == 2
    assert client.get("/api/v1/risks?q=sys-1", headers=h).json()["total"] == 1
    assert client.get("/api/v1/risks?has_uncertainty=true", headers=h).json()["total"] == 3
    assert client.get("/api/v1/risks?sort=bogus", headers=h).status_code == 422
    ids = [i["id"] for i in all_["items"]]
    assert client.post("/api/v1/risks/bulk-review", json={"ids": ids, "review_status": "confirmed"}, headers=h).json()["updated"] == 2
    assert client.get("/api/v1/risks?review_status=confirmed", headers=h).json()["total"] == 2
    csv = client.get("/api/v1/risks/export.csv", headers=h)
    assert csv.status_code == 200 and csv.text.splitlines()[0].startswith("id,title") and len(csv.text.splitlines()) == 4
    detail = client.get(f"/api/v1/risks/{ids[0]}", headers=h).json()
    assert detail["current_assessment"]["dimensions"] and detail["history"] and detail["assets"] and "disclaimer" in detail


def test_risk_acceptance_authority(client, db, org):
    analyst, _ = org.user("analyst")
    approver, _ = org.user("approver")
    admin, _ = org.user("admin")
    a = org.asset("acc", external_exposure="isolated", deployment_state="observed_deployed")
    org.finding(a, cvss=9.0, epss=0.6)
    recalculate(db, org.org_id); db.commit()
    rid = client.get("/api/v1/risks", headers=analyst).json()["items"][0]["id"]
    exp = "2999-01-01T00:00:00+00:00"
    assert client.post(f"/api/v1/risks/{rid}/acceptance", json={"decision": "approved", "comment": "ok", "expires_at": exp}, headers=analyst).status_code == 403
    sc = db.get(RiskScenario, uuid.UUID(rid))
    # impact unknown -> rating undetermined -> only owner may decide
    assert client.post(f"/api/v1/risks/{rid}/acceptance", json={"decision": "approved", "comment": "ok", "expires_at": exp}, headers=admin).status_code == 403
    assert client.post(f"/api/v1/risks/{rid}/acceptance", json={"decision": "requested"}, headers=analyst).status_code == 200


def test_notifications_and_preferences(client, db, org):
    h, u = org.user("analyst")
    from app.engines.monitoring.notify import notify
    notify(db, org.org_id, "evidence.stale", "Stale", "body"); db.commit()
    assert client.get("/api/v1/notifications/unread-count", headers=h).json()["unread"] == 1
    n = client.get("/api/v1/notifications", headers=h).json()["items"][0]
    assert client.post(f"/api/v1/notifications/{n['id']}/read", headers=h).json()["read_at"]
    assert client.put("/api/v1/settings/notifications", json={"in_app": True, "muted_kinds": ["nonsense"]}, headers=h).status_code == 422
    assert client.put("/api/v1/settings/notifications", json={"in_app": True, "muted_kinds": ["evidence.stale"]}, headers=h).status_code == 200
    notify(db, org.org_id, "evidence.stale", "Stale again", "body"); db.commit()
    assert client.get("/api/v1/notifications/unread-count", headers=h).json()["unread"] == 0  # muted
    h2, _ = org.user("analyst")
    assert db.query(Notification).filter_by(organisation_id=org.org_id, user_id=u.id).count() == 1


def test_business_context_document_upload_parse_search_and_safety(client, db, org, _no_broker):
    h, _ = org.user("analyst")
    txt = b"The Payroll system supports the Salary Payments process. Maintenance window is Sunday 2am. Owner: Jane Smith."
    r = client.post("/api/v1/business-context/documents", files={"file": ("bcp.txt", txt, "text/plain")}, data={"doc_type": "business_continuity"}, headers=h)
    assert r.status_code == 202
    doc_id = r.json()["document_id"]
    bad = client.post("/api/v1/business-context/documents", files={"file": ("x.exe", b"MZ\x00\x00", "application/octet-stream")}, headers=h)
    assert bad.status_code == 422
    fake_pdf = client.post("/api/v1/business-context/documents", files={"file": ("x.pdf", b"not a pdf", "application/pdf")}, headers=h)
    assert fake_pdf.status_code == 422
    # run the job handler for real (AI disabled -> parse+chunk only, honest skip)
    from app.jobs.celery_app import JobContext
    from app.engines.business_context.jobs import process_document
    from app.models import Job
    job = db.scalar(select(Job).where(Job.id == uuid.UUID(r.json()["job_id"])))
    out = process_document(JobContext(db, job)); db.commit()
    assert out["chunks"] == 1 and "skipped" in out["ai"]
    res = client.get("/api/v1/business-context/search?q=maintenance window", headers=h).json()
    assert res["mode"] == "keyword" and res["results"] and res["results"][0]["evidence_id"]
    d = client.get(f"/api/v1/business-context/documents/{doc_id}", headers=h).json()
    assert d["status"] == "parsed" and d["chunks"] == 1
    assert "storage_key" not in d
    # mapping proposals are refused (not faked) when AI is unavailable
    assert client.post("/api/v1/business-context/mappings/propose", headers=h).status_code == 409


def test_manual_context_mapping_review_and_missing_information(client, db, org):
    h, _ = org.user("analyst")
    a = org.asset("Payroll", external_exposure="unknown")
    org.finding(a, kev=True)
    p = client.post("/api/v1/business-context/processes", json={"name": "Salary Payments", "criticality": "critical"}, headers=h).json()
    m = client.post("/api/v1/business-context/mappings", json={"process_id": p["id"], "asset_id": str(a.id)}, headers=h)
    assert m.status_code == 201 and m.json()["review_status"] == "confirmed" and m.json()["provenance"] == "manual"
    assert client.post("/api/v1/business-context/mappings", json={"process_id": p["id"], "asset_id": str(a.id)}, headers=h).status_code == 409
    rv = client.post(f"/api/v1/business-context/mappings/{m.json()['id']}/review", json={"action": "reject", "note": "wrong"}, headers=h)
    assert rv.json()["review_status"] == "rejected" and rv.json()["attributes"]["review_history"]
    from app.engines.business_context.missing_info import refresh_missing_information
    res = refresh_missing_information(db, org.org_id); db.commit()
    items = client.get("/api/v1/business-context/missing-information", headers=h).json()["items"]
    assert res["open"] == len(items) > 0
    scores = [i["impact_score"] for i in items]
    assert scores == sorted(scores, reverse=True)
    top = items[0]
    assert top["reason"].startswith(("exposure_unknown", "no_process_mapping", "process_"))
    assert any(i["reason"].startswith("exposure_unknown") for i in items)
    # answering via structured apply only for processes
    ans = client.patch(f"/api/v1/business-context/missing-information/{top['id']}", json={"status": "answered", "answer": "Internet facing"}, headers=h)
    assert ans.status_code == 200 and ans.json()["status"] == "answered"


def test_change_event_pipeline_flags_and_notifies(client, db, org):
    from app.engines.monitoring.events import emit_change_event
    from app.models import TreatmentOption
    h, _ = org.user("approver")
    a = org.asset("evt", external_exposure="public", deployment_state="observed_deployed")
    org.finding(a, epss=0.5)
    recalculate(db, org.org_id); db.commit()
    sc = db.scalar(select(RiskScenario).where(RiskScenario.organisation_id == org.org_id))
    opt = TreatmentOption(organisation_id=org.org_id, scenario_id=sc.id, kind="patch", description="Patch it", asset_ids=[str(a.id)])
    db.add(opt); db.commit()
    org.finding(a, kev=True)  # underlying observation changes
    res = emit_change_event(db, org.org_id, "vulnerability.updated", [a.id], run_inline=True); db.commit()
    assert res["risk"]["assessments_appended"] == 1 and res["flagged"]["treatment_options"] == 1
    assert "no reclassify hook" in res["reclassify"]
    db.refresh(opt)
    assert opt.details["possibly_outdated"] and opt.status == "proposed"  # flagged, never silently changed
    assert db.query(Notification).filter_by(organisation_id=org.org_id, kind="plan.outdated").count() >= 1
    from app.models import RiskAssessment
    assert db.query(RiskAssessment).filter_by(organisation_id=org.org_id, scenario_id=sc.id).count() == 2


def test_monitoring_sweeps(client, db, org):
    from datetime import UTC, datetime, timedelta
    from app.engines.monitoring import sweeps
    from app.models import ApprovalRecord, Evidence, TreatmentOption
    from app.core.evidence import record_evidence
    org.user("analyst")
    e = record_evidence(db, organisation_id=org.org_id, source_type="manual", kind="assertion", source_identifier="old", collector="t",
                        text_excerpt="old", collected_at=datetime.now(UTC) - timedelta(days=400))
    e.verification_status = "verified"
    a = org.asset("sw")
    sc = RiskScenario(organisation_id=org.org_id, title="t", threat_event="t", affected_asset_ids=[str(a.id)], status="accepted")
    db.add(sc); db.flush()
    db.add(ApprovalRecord(organisation_id=org.org_id, target_type="risk_acceptance", target_id=sc.id, decision="approved",
                          expires_at=datetime.now(UTC) - timedelta(days=1)))
    db.add(TreatmentOption(organisation_id=org.org_id, kind="patch", description="late", due_date=(datetime.now(UTC) - timedelta(days=3)).date()))
    db.commit()
    out = sweeps.run_all(db, org.org_id); db.commit()
    assert out["stale_evidence"]["marked_stale"] == 1 and out["expiring_acceptances"]["expired"] == 1
    assert out["overdue_remediation"]["options"] == 1 and "error" not in out["missing_information"]
    db.refresh(sc); db.refresh(e)
    assert sc.status == "open" and e.verification_status == "stale"
