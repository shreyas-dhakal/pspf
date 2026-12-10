"""Pure unit tests of the deterministic risk engine (no DB, no AI)."""
import pytest

from app.engines.risk_assessment.config import RiskConfig
from app.engines.risk_assessment.scoring import (
    UNDETERMINED, AssetFacts, ControlFacts, FindingFacts, ProcessFacts, RiskInputs, assess,
)

pytestmark = pytest.mark.pure
CFG = RiskConfig()


def inputs(*, exposure="public", lifecycle="eol", kev=False, epss=None, cvss=9.8, crit="critical", sens="high",
           controls=None, deployed="observed_deployed", conf="high", process=True, relationships=True):
    a = AssetFacts(id="a1", name="Legacy CRM", exposure=exposure, deployment_state=deployed, lifecycle_state=lifecycle,
                   dependents=0, relationships_known=relationships)
    f = FindingFacts(id="f1", asset_id="a1", vuln_id="CVE-X", cvss=cvss, kev=kev, epss=epss, match_confidence=conf)
    p = [ProcessFacts(id="p1", name="Payments", criticality=crit, sensitivity=sens)] if process else []
    return RiskInputs(assets=[a], findings=[f], processes=p, unreviewed_process_mappings=0, controls=controls or [],
                      evidence_qualities=["high"], evidence_ids=["e1"])


def ctl(evidenced, eff="effective", claimed=True):
    return ControlFacts(control_id="c1", name="WAF", claimed=claimed, effectiveness=eff, evidenced=evidenced, evidence_ids=["e1"] if evidenced else [])


def test_claimed_control_without_evidence_does_not_reduce_risk():
    base = assess(inputs(epss=0.4, exposure="internal"), CFG)
    claimed = assess(inputs(epss=0.4, exposure="internal", controls=[ctl(False)]), CFG)
    assert claimed.residual_likelihood == base.residual_likelihood == base.likelihood
    assert any("not evidenced" in u["reason"] for u in claimed.uncertainties if u["dimension"] == "controls")


def test_evidenced_control_reduces_residual_not_inherent():
    base = assess(inputs(epss=0.4, exposure="internal"), CFG)
    ev = assess(inputs(epss=0.4, exposure="internal", controls=[ctl(True)]), CFG)
    assert ev.likelihood == base.likelihood and ev.inherent_rating == base.inherent_rating
    assert ev.residual_likelihood == max(1, base.likelihood - 2)
    assert ev.residual_rating != "extreme" or ev.residual_likelihood * ev.residual_impact >= 17


def test_ineffective_evidenced_control_gives_no_reduction():
    r = assess(inputs(epss=0.4, exposure="internal", controls=[ctl(True, eff="ineffective")]), CFG)
    assert r.residual_likelihood == r.likelihood


def test_control_reduction_capped():
    many = [ControlFacts(f"c{i}", f"c{i}", True, "effective", True, ["e1"]) for i in range(5)]
    r = assess(inputs(epss=0.8, exposure="internal", controls=many), CFG)
    assert r.likelihood - r.residual_likelihood <= CFG.control_max_total_reduction


def test_kev_confirmed_exposed_critical_escalates_and_controls_cannot_undo():
    r = assess(inputs(kev=True, controls=[ctl(True)]), CFG)
    top = CFG.ordered_ratings()[-1]
    assert r.inherent_rating == top and r.residual_rating == top
    assert r.mandatory_treatment and any(e["applied"] for e in r.escalations)


def test_kev_but_exposure_unknown_does_not_escalate_but_is_flagged():
    r = assess(inputs(kev=True, exposure="unknown"), CFG)
    assert not any(e.get("applied") for e in r.escalations)
    assert any(e.get("pending_unknown") for e in r.escalations)
    assert any(u["dimension"] == "escalation" for u in r.uncertainties)


def test_kev_not_confirmed_when_match_low_confidence_or_not_deployed():
    assert not any(e.get("applied") for e in assess(inputs(kev=True, conf="low"), CFG).escalations)
    assert not any(e.get("applied") for e in assess(inputs(kev=True, deployed="declared"), CFG).escalations)


def test_unknown_business_context_is_uncertainty_and_rating_undetermined_with_range():
    r = assess(inputs(process=False, epss=0.4), CFG)
    assert r.impact is None and r.inherent_rating == UNDETERMINED
    assert r.dimensions["criticality"]["known"] is False
    assert any(u["dimension"] == "criticality" for u in r.uncertainties)
    assert r.explanation["rating_range"]["if_impact_known"]["min"] in CFG.ordered_ratings()


def test_unknown_exposure_not_treated_as_safe_or_critical():
    r = assess(inputs(exposure="unknown", epss=0.4), CFG)
    assert r.dimensions["exposure"]["score"] is None
    assert any(u["dimension"] == "exposure" for u in r.uncertainties)


def test_dimensions_are_separate_and_explained():
    r = assess(inputs(epss=0.4), CFG)
    assert set(r.dimensions) == {"severity", "exploitation", "exposure", "lifecycle", "criticality", "sensitivity", "dependencies", "controls", "confidence"}
    assert r.explanation["steps"] and r.explanation["matrix_config_version"]


def test_input_hash_stable_and_changes_with_inputs():
    a, b = assess(inputs(epss=0.4), CFG), assess(inputs(epss=0.4), CFG)
    assert a.input_hash == b.input_hash
    assert assess(inputs(epss=0.9), CFG).input_hash != a.input_hash


def test_matrix_config_validation():
    with pytest.raises(ValueError):
        RiskConfig(likelihood_levels=CFG.likelihood_levels[:4])
    with pytest.raises(ValueError):
        RiskConfig(appetite_max_acceptable_rating="nonexistent")
    c = RiskConfig(thresholds=[{"rating": "ok", "min_score": 1}, {"rating": "bad", "min_score": 12}],
                   appetite_max_acceptable_rating="ok", mandatory_treatment_min_rating="bad",
                   acceptance_authority={"ok": "analyst", "bad": "owner"}, escalation_rules=[])
    assert c.rating_for(11) == "ok" and c.rating_for(12) == "bad"
    assert all(l.label and l.definition for l in c.likelihood_levels + c.impact_levels)
