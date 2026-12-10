import uuid

from sqlalchemy import select

from app.engines.risk_assessment.service import recalculate
from app.models import (
    AssetRelationship, BusinessProcess, ControlAssessment, Evidence, EvidenceLink, RiskAssessment, RiskScenario, SecurityControl,
)
from app.core.evidence import record_evidence


def _map_process(org, asset, crit="critical", status="confirmed"):
    p = BusinessProcess(organisation_id=org.org_id, name=f"proc-{uuid.uuid4().hex[:5]}", criticality=crit, data_sensitivity="high")
    org.db.add(p)
    org.db.flush()
    org.db.add(AssetRelationship(organisation_id=org.org_id, source_node_type="business_process", source_node_id=p.id, target_node_type="asset",
                                 target_node_id=asset.id, rel_type="DEPENDS_ON", provenance="confirmed" if status == "confirmed" else "inferred",
                                 review_status=status))
    org.db.commit()
    return p


def test_scenarios_aggregate_findings_not_one_to_one(db, org):
    a = org.asset("Billing", external_exposure="internal", deployment_state="observed_deployed")
    for _ in range(3):
        org.finding(a, cvss=7.5, epss=0.2)
    r = recalculate(db, org.org_id)
    db.commit()
    scs = db.scalars(select(RiskScenario).where(RiskScenario.organisation_id == org.org_id)).all()
    assert len(scs) == 1 and len(scs[0].finding_ids) == 3 and r["assessments_appended"] == 1
    assert scs[0].threat_event and scs[0].weakness


def test_kev_exposed_critical_escalates_with_confirmed_mapping_only(db, org):
    a = org.asset("Portal", external_exposure="public", deployment_state="observed_deployed")
    org.finding(a, cvss=9.8, kev=True, conf="high")
    _map_process(org, a, status="unreviewed")  # inferred, unreviewed: must NOT count
    recalculate(db, org.org_id); db.commit()
    cur = db.scalar(select(RiskAssessment).where(RiskAssessment.organisation_id == org.org_id, RiskAssessment.is_current.is_(True)))
    assert cur.impact is None and cur.inherent_rating == "undetermined"
    assert any("await review" in u["reason"] for u in cur.uncertainties)
    _map_process(org, a, status="confirmed")
    recalculate(db, org.org_id); db.commit()
    cur = db.scalar(select(RiskAssessment).where(RiskAssessment.organisation_id == org.org_id, RiskAssessment.is_current.is_(True)))
    assert cur.escalation_rules_applied and cur.residual_rating == "extreme"
    hist = db.scalars(select(RiskAssessment).where(RiskAssessment.organisation_id == org.org_id)).all()
    assert len(hist) == 2 and sum(h.is_current for h in hist) == 1  # history preserved, single current


def test_recalc_is_idempotent_when_nothing_changed(db, org):
    a = org.asset("X", external_exposure="internal")
    org.finding(a, epss=0.5)
    recalculate(db, org.org_id); db.commit()
    r2 = recalculate(db, org.org_id); db.commit()
    assert r2["assessments_appended"] == 0
    assert db.query(RiskAssessment).filter_by(organisation_id=org.org_id).count() == 1


def test_control_reduces_only_when_evidence_linked(db, org):
    a = org.asset("Y", external_exposure="internal", deployment_state="observed_deployed")
    org.finding(a, epss=0.8)
    _map_process(org, a)
    c = SecurityControl(organisation_id=org.org_id, name="Segmentation")
    db.add(c); db.flush()
    ca = ControlAssessment(organisation_id=org.org_id, control_id=c.id, asset_id=a.id, claimed=True, effectiveness="effective",
                           effectiveness_evidenced=True)  # flag set but NO evidence link
    db.add(ca); db.commit()
    recalculate(db, org.org_id); db.commit()
    cur = db.scalar(select(RiskAssessment).where(RiskAssessment.organisation_id == org.org_id, RiskAssessment.is_current.is_(True)))
    assert cur.residual_likelihood == cur.likelihood
    ev = record_evidence(db, organisation_id=org.org_id, source_type="manual", kind="assertion", source_identifier="pentest", collector="t",
                         text_excerpt="Segmentation validated by penetration test", link_to=[("control_assessment", ca.id, "supports")])
    db.commit()
    recalculate(db, org.org_id); db.commit()
    cur = db.scalar(select(RiskAssessment).where(RiskAssessment.organisation_id == org.org_id, RiskAssessment.is_current.is_(True)))
    assert cur.residual_likelihood < cur.likelihood
    ev.verification_status = "rejected"; db.commit()  # rejected evidence stops counting
    recalculate(db, org.org_id); db.commit()
    cur = db.scalar(select(RiskAssessment).where(RiskAssessment.organisation_id == org.org_id, RiskAssessment.is_current.is_(True)))
    assert cur.residual_likelihood == cur.likelihood


def test_lifecycle_only_scenario_and_closing(db, org):
    a = org.asset("Old OS", asset_type="operating_system", external_exposure="isolated")
    org.lifecycle(a, "eol")
    recalculate(db, org.org_id); db.commit()
    sc = db.scalar(select(RiskScenario).where(RiskScenario.organisation_id == org.org_id))
    assert sc and "lifecycle" in sc.weakness
    org.lifecycle(a, "supported")  # new record also current; make the old one non-current
    from app.models import LifecycleRecord
    for r in db.scalars(select(LifecycleRecord).where(LifecycleRecord.asset_id == a.id, LifecycleRecord.state == "eol")):
        r.is_current = False
    db.commit()
    recalculate(db, org.org_id); db.commit()
    db.refresh(sc)
    assert sc.status == "no_longer_applicable"
