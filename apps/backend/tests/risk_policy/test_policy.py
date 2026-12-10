import json
from datetime import date

import pytest
from sqlalchemy import select

from app.engines.policy import service as svc
from app.engines.policy.loader import FrameworkFileError, frameworks_dir, seed_all, validate_doc
from app.models import PolicyFramework, PolicyRequirement, PolicyVersion, RequirementAssessment


def _req(db, key):
    return db.scalar(select(PolicyRequirement).where(PolicyRequirement.requirement_key == key))


def test_loader_idempotent_and_content(db):
    seed_all(db); db.commit()
    n1 = db.query(PolicyRequirement).count()
    r2 = seed_all(db); db.commit()
    assert db.query(PolicyRequirement).count() == n1
    assert all(v["requirements"] == 0 and v["version"] == 0 for v in r2.values())
    fw = db.scalar(select(PolicyFramework).where(PolicyFramework.key == "pspf-direction-002-2026"))
    v = db.scalar(select(PolicyVersion).where(PolicyVersion.framework_id == fw.id))
    assert "pspf-direction-002-2026_0.pdf" in " ".join(v.source_urls["urls"])
    assert v.source_urls["source_document_sha256"]
    stock, sogs = _req(db, "D002-2026.1"), _req(db, "D002-2026.4")
    assert stock.deadline == date(2027, 3, 31) and sogs.deadline == date(2026, 12, 31)
    assert stock.obligation_type == "mandatory" and _req(db, "D002-2026.1.PUBLIC-FACING").obligation_type == "recommendation"
    for k in ("a", "b", "c", "d"):
        r = _req(db, f"D002-2026.2.{k}")
        assert r.obligation_type == "mandatory" and r.parent_id == _req(db, "D002-2026.2").id
    assert all(r.authoritative_source.startswith("https://www.protectivesecurity.gov.au/") for r in db.scalars(
        select(PolicyRequirement).where(PolicyRequirement.policy_version_id == v.id)))


def test_framework_file_validation():
    doc = json.loads(next(frameworks_dir().glob("pspf*.json")).read_text())
    validate_doc(doc)
    doc["requirements"][0]["obligation_type"] = "invented"
    with pytest.raises(FrameworkFileError):
        validate_doc(doc)


def test_status_transitions_and_roles(db, org):
    seed_all(db); db.commit()
    r = _req(db, "D002-2026.2.a")
    _, user = org.user("analyst")
    # evidence stages by analyst OK
    svc.set_status(db, org.org_id, r, "in_progress", actor=user.id, role="analyst")
    # analyst cannot confirm; system cannot confirm; cannot jump to confirmed from in_progress
    with pytest.raises(svc.TransitionError):
        svc.set_status(db, org.org_id, r, "org_confirmed", actor=user.id, role="analyst", justification="x" * 30)
    svc.set_status(db, org.org_id, r, "pending_human_review", actor=user.id, role="analyst")
    with pytest.raises(svc.TransitionError, match="approver"):
        svc.set_status(db, org.org_id, r, "org_confirmed", actor=user.id, role="analyst", justification="x" * 30)
    with pytest.raises(svc.TransitionError, match="justification"):
        svc.set_status(db, org.org_id, r, "org_confirmed", actor=user.id, role="approver")
    with pytest.raises(svc.TransitionError, match="evidence"):  # short justification + unsatisfied evidence
        svc.set_status(db, org.org_id, r, "org_confirmed", actor=user.id, role="approver", justification="done")
    with pytest.raises(svc.TransitionError, match="evidence-collection"):
        svc.set_status(db, org.org_id, r, "org_confirmed", actor=None, role="owner", justification="y" * 30, system=True)
    ra = svc.set_status(db, org.org_id, r, "org_confirmed", actor=user.id, role="approver",
                        justification="Approved by delegate; target document recorded outside the platform.")
    db.commit()
    rows = db.scalars(select(RequirementAssessment).where(RequirementAssessment.organisation_id == org.org_id, RequirementAssessment.requirement_id == r.id)).all()
    assert [x.status for x in sorted(rows, key=lambda x: x.created_at)] == ["in_progress", "pending_human_review", "org_confirmed"]
    assert sum(x.is_current for x in rows) == 1 and ra.is_current


def test_refresh_never_overrides_human_status_and_coverage_has_no_percentage(db, org):
    seed_all(db); db.commit()
    org.asset("a1")
    res = svc.refresh_from_platform(db, org.org_id); db.commit()
    assert res["changed"]
    stock = _req(db, "D002-2026.1")
    cur = svc.current_assessment(db, org.org_id, stock.id)
    assert cur.status in ("in_progress", "evidence_missing")  # inventory present but scope/classification missing
    svc.set_status(db, org.org_id, stock, "pending_human_review", actor=None, role="analyst")
    svc.refresh_from_platform(db, org.org_id); db.commit()
    assert svc.current_assessment(db, org.org_id, stock.id).status == "pending_human_review"
    v = db.scalar(select(PolicyVersion).where(PolicyVersion.id == stock.policy_version_id))
    cov = svc.coverage(db, org.org_id, v.id)
    blob = json.dumps(cov).lower()
    assert "percent" not in blob and "%" not in blob and "score" not in blob.replace("compliance score", "")
    assert cov["stages"]["regulatory_conformity_verified"] == "not determined by this platform"
    assert cov["by_status"]["pending_human_review"] == 1


def test_guidance_import_is_org_private(client, db, org, org2):
    h1, _ = org.user("admin")
    h2, _ = org2.user("admin")
    body = {"framework_slug": "explanatory-note", "name": "Imported note", "authority": "Home Affairs", "version": "1",
            "source_urls": ["https://example.test/note"], "attestation": "Transcribed from the official note by the importer.",
            "requirements": [{"key": "N.1", "obligation_type": "recommendation", "text": "Do a thing.", "authoritative_source": "https://example.test/note#1"}]}
    assert client.post("/api/v1/policies/guidance-imports", json=body, headers=h1).status_code == 201
    k1 = [f["key"] for f in client.get("/api/v1/policies/frameworks", headers=h1).json()]
    k2 = [f["key"] for f in client.get("/api/v1/policies/frameworks", headers=h2).json()]
    assert any(k.startswith("org:") for k in k1) and not any(k.startswith("org:") for k in k2)
    analyst, _ = org.user("analyst")
    assert client.post("/api/v1/policies/guidance-imports", json=body, headers=analyst).status_code == 403
