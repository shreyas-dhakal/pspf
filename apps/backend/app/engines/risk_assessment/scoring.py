"""Deterministic contextual risk scoring. NO LLM is involved in any value computed here.

Dimensions stay separate (each: score 1-5 or None=unknown, with basis). Unknown never defaults to 'safe' or
'critical': it is carried as an explicit uncertainty. Controls reduce residual likelihood ONLY when effectiveness
is evidenced. Escalation rules can only raise ratings, and are not undone by controls.
"""
import hashlib
import json
import re
from dataclasses import dataclass, field

from app.engines.risk_assessment.config import HIGHEST, RiskConfig

CRIT = {"critical": 5, "high": 4, "medium": 3, "low": 2, "minimal": 1}
LIFECYCLE = {"eol": 5, "end_all_verified_support": 5, "end_standard_support": 4, "extended_support": 4,
             "approaching_eos": 3, "supported": 1, "custom": None, "unknown": None, "conflicting": None}
EXPOSURE = {"public": 5, "internal": 3, "isolated": 1}
QUALITY_RANK = {"low": 0, "medium": 1, "high": 2}
OPEN_FINDING = {"open", "under_review", "unknown"}


@dataclass
class AssetFacts:
    id: str
    name: str
    exposure: str = "unknown"
    deployment_state: str = "declared"
    lifecycle_state: str = "unknown"
    dependents: int = 0
    relationships_known: bool = False
    owner_known: bool = False


@dataclass
class FindingFacts:
    id: str
    asset_id: str
    vuln_id: str
    cvss: float | None = None
    kev: bool = False
    epss: float | None = None
    match_confidence: str = "unknown"
    status: str = "open"


@dataclass
class ProcessFacts:
    id: str
    name: str
    criticality: str = "unknown"
    sensitivity: str = "unknown"
    is_critical: bool | None = None


@dataclass
class ControlFacts:
    control_id: str
    name: str
    claimed: bool
    effectiveness: str  # effective|partial|ineffective|unknown
    evidenced: bool  # flag AND at least one supporting, non-rejected evidence link
    evidence_ids: list[str] = field(default_factory=list)


@dataclass
class RiskInputs:
    assets: list[AssetFacts]
    findings: list[FindingFacts]
    processes: list[ProcessFacts]  # CONFIRMED mappings only
    unreviewed_process_mappings: int
    controls: list[ControlFacts]
    evidence_qualities: list[str]
    evidence_ids: list[str]
    critical_process_ids: set[str] = field(default_factory=set)


@dataclass
class Dim:
    score: int | None
    basis: str

    def d(self) -> dict:
        return {"score": self.score, "known": self.score is not None, "basis": self.basis}


def _sev(cvss: float | None) -> int | None:
    if cvss is None:
        return None
    return 5 if cvss >= 9 else 4 if cvss >= 7 else 3 if cvss >= 4 else 2 if cvss > 0 else 1


def _epss(e: float) -> int:
    return 5 if e >= 0.7 else 4 if e >= 0.3 else 3 if e >= 0.1 else 2 if e >= 0.01 else 1


def norm_key(v: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (v or "").lower()).strip("_")


def compute_dimensions(inp: RiskInputs, cfg: RiskConfig) -> tuple[dict[str, Dim], list[dict]]:
    unc: list[dict] = []
    open_f = [f for f in inp.findings if f.status in OPEN_FINDING]

    # severity
    sev = [s for s in (_sev(f.cvss) for f in open_f) if s is not None]
    d_sev = Dim(max(sev) if sev else None,
                f"max CVSS {max((f.cvss for f in open_f if f.cvss is not None), default=None)} across {len(open_f)} open findings"
                if sev else ("no open findings" if not open_f else "no CVSS scores available for open findings"))
    if open_f and not sev:
        unc.append({"dimension": "severity", "reason": "Open findings have no CVSS score."})

    # exploitation likelihood
    kev = [f for f in open_f if f.kev]
    epss_vals = [f.epss for f in open_f if f.epss is not None]
    if kev:
        d_exp = Dim(5, f"{len(kev)} finding(s) listed in CISA KEV: {', '.join(sorted({f.vuln_id for f in kev})[:5])}")
    elif epss_vals:
        d_exp = Dim(_epss(max(epss_vals)), f"max EPSS {max(epss_vals):.4f}; no KEV listing recorded")
    else:
        d_exp = Dim(None, "no EPSS score and no KEV listing recorded")
        if open_f:
            unc.append({"dimension": "exploitation", "reason": "No EPSS/KEV data for open findings."})

    # exposure
    known = [EXPOSURE[a.exposure] for a in inp.assets if a.exposure in EXPOSURE]
    unknown_assets = [a for a in inp.assets if a.exposure not in EXPOSURE]
    d_expo = Dim(max(known) if known else None,
                 f"exposure per asset: {', '.join(f'{a.name}={a.exposure}' for a in inp.assets[:6])}")
    if unknown_assets:
        unc.append({"dimension": "exposure", "reason": f"External exposure unknown for {len(unknown_assets)} affected asset(s).",
                    "asset_ids": [a.id for a in unknown_assets]})

    # lifecycle
    lc = [LIFECYCLE.get(a.lifecycle_state) for a in inp.assets]
    lc_known = [x for x in lc if x is not None]
    d_life = Dim(max(lc_known) if lc_known else None,
                 f"lifecycle states: {', '.join(sorted({a.lifecycle_state for a in inp.assets}))}")
    if any(x is None for x in lc):
        unc.append({"dimension": "lifecycle", "reason": "Lifecycle/support state unknown or conflicting for some affected assets."})

    # business criticality & sensitivity (confirmed mappings only)
    crit_vals = []
    for p in inp.processes:
        v = CRIT.get(norm_key(p.criticality))
        if p.is_critical or p.id in inp.critical_process_ids:
            v = 5
        if v is not None:
            crit_vals.append(v)
    d_crit = Dim(max(crit_vals) if crit_vals else None,
                 f"confirmed business processes: {', '.join(p.name for p in inp.processes[:6])}" if inp.processes
                 else "no confirmed business process mapping")
    if not crit_vals:
        unc.append({"dimension": "criticality", "reason": "Business criticality unknown: no confirmed process mapping with stated criticality."})
    if inp.unreviewed_process_mappings:
        unc.append({"dimension": "criticality", "reason": f"{inp.unreviewed_process_mappings} inferred process mapping(s) await review and are NOT used."})
    sens_vals, bad_sens = [], []
    for p in inp.processes:
        k = norm_key(p.sensitivity)
        if k in ("", "unknown"):
            continue
        if k in cfg.sensitivity_scale:
            sens_vals.append(cfg.sensitivity_scale[k])
        else:
            bad_sens.append(p.sensitivity)
    d_sens = Dim(max(sens_vals) if sens_vals else None, "data sensitivity from confirmed processes" if sens_vals else "unknown")
    if not sens_vals:
        unc.append({"dimension": "sensitivity", "reason": "Data sensitivity unknown."})
    if bad_sens:
        unc.append({"dimension": "sensitivity", "reason": f"Unrecognised sensitivity values ignored: {sorted(set(bad_sens))}. Map them in risk settings."})

    # operational dependencies
    if any(a.relationships_known for a in inp.assets):
        n = sum(a.dependents for a in inp.assets)
        d_dep = Dim(1 if n == 0 else 2 if n == 1 else 3 if n <= 3 else 4 if n <= 9 else 5, f"{n} dependent node(s) in recorded relationships")
    else:
        d_dep = Dim(None, "no relationships recorded")
        unc.append({"dimension": "dependencies", "reason": "No dependency relationships recorded; operational dependency is unknown."})

    # controls (reported separately; effect applied in residual only)
    evidenced = [c for c in inp.controls if c.evidenced and c.claimed]
    claimed_only = [c for c in inp.controls if c.claimed and not c.evidenced]
    d_ctl = Dim(None if not inp.controls else len(evidenced),
                f"{len(evidenced)} control(s) with evidenced effectiveness; {len(claimed_only)} claimed without evidence")
    for c in claimed_only:
        unc.append({"dimension": "controls", "reason": f"Control '{c.name}' is claimed but effectiveness is not evidenced; no risk reduction applied.",
                    "control_id": c.control_id})

    # evidence confidence
    ranks = [QUALITY_RANK[q] for q in inp.evidence_qualities if q in QUALITY_RANK]
    if not inp.evidence_qualities:
        conf = "unknown"
    elif ranks:
        conf = {0: "low", 1: "medium", 2: "high"}[min(ranks)]
    else:
        conf = "unknown"
    d_conf = Dim({"low": 1, "medium": 3, "high": 5}.get(conf), f"lowest evidence quality: {conf} across {len(inp.evidence_ids)} evidence record(s)")
    if conf in ("unknown", "low"):
        unc.append({"dimension": "confidence", "reason": f"Evidence quality is {conf}."})

    dims = {"severity": d_sev, "exploitation": d_exp, "exposure": d_expo, "lifecycle": d_life,
            "criticality": d_crit, "sensitivity": d_sens, "dependencies": d_dep, "controls": d_ctl, "confidence": d_conf}
    return dims, unc


@dataclass
class Result:
    likelihood: int | None
    impact: int | None
    inherent_rating: str
    residual_likelihood: int | None
    residual_impact: int | None
    residual_rating: str
    dimensions: dict
    uncertainties: list
    explanation: dict
    escalations: list
    evidence_quality: str
    mandatory_treatment: bool
    exceeds_appetite: bool | None
    acceptance_min_role: str | None
    input_hash: str


UNDETERMINED = "undetermined"


def _clamp(x: int) -> int:
    return max(1, min(5, x))


def _eval_rule(rule, facts: dict) -> tuple[bool | None, list[str]]:
    """Three-valued: True / False / None(unknown). Unknown never satisfies a rule."""
    unknown_keys, result = [], True
    for k, want in rule.when.items():
        if k == "kev_confirmed":
            have: object = facts["kev_confirmed"]
        elif k == "exposure_in":
            have = facts["exposure"]
            if have is None:
                unknown_keys.append(k)
                continue
            result &= have in want
            continue
        elif k.endswith("_min") and k != "rating_min":
            dim = k[:-4]
            have = facts["dims"].get(dim)
            if have is None:
                unknown_keys.append(k)
                continue
            result &= have >= want
            continue
        elif k == "rating_min":
            result &= facts["rating_idx"] >= facts["order"].index(want) if want in facts["order"] else False
            continue
        else:
            result = False
            continue
        result &= (have == want)
    if not result:
        return False, []
    if unknown_keys:
        return None, unknown_keys
    return True, []


def assess(inp: RiskInputs, cfg: RiskConfig) -> Result:
    dims, unc = compute_dimensions(inp, cfg)
    ds = {k: v.score for k, v in dims.items()}
    steps: list[dict] = []

    # ---- likelihood ----------------------------------------------------------------------------------------
    open_f = [f for f in inp.findings if f.status in OPEN_FINDING]
    L: int | None
    if ds["exploitation"] is not None:
        L, base = ds["exploitation"], "exploitation likelihood (KEV/EPSS)"
    elif ds["severity"] is not None:
        L, base = ds["severity"], "technical severity (exploitation data unknown)"
        unc.append({"dimension": "likelihood", "reason": "Likelihood base derived from CVSS severity because exploitation intelligence is unavailable."})
    elif ds["lifecycle"] is not None and ds["lifecycle"] >= 4:
        L, base = cfg.lifecycle_only_likelihood, "configured lifecycle-only likelihood (no vulnerability findings)"
    else:
        L, base = None, "insufficient information"
    steps.append({"step": "base_likelihood", "value": L, "basis": base})
    if L is not None:
        if ds["exposure"] == 5:
            L += 1; steps.append({"step": "exposure_adjustment", "delta": +1, "basis": "public exposure"})
        elif ds["exposure"] == 1:
            L -= 1; steps.append({"step": "exposure_adjustment", "delta": -1, "basis": "isolated"})
        elif ds["exposure"] is None:
            steps.append({"step": "exposure_adjustment", "delta": 0, "basis": "exposure unknown - no adjustment"})
        if open_f and ds["lifecycle"] is not None and ds["lifecycle"] >= 4:
            L += 1; steps.append({"step": "lifecycle_adjustment", "delta": +1, "basis": "vendor security support ended"})
        L = _clamp(L)

    # ---- impact --------------------------------------------------------------------------------------------
    known_imp = [x for x in (ds["criticality"], ds["sensitivity"]) if x is not None]
    I: int | None = max(known_imp) if known_imp else None
    steps.append({"step": "base_impact", "value": I,
                  "basis": "max(business criticality, data sensitivity)" if known_imp else "business criticality and sensitivity unknown"})
    if I is not None and ds["dependencies"] is not None and ds["dependencies"] >= 4:
        I = _clamp(I + 1); steps.append({"step": "dependency_adjustment", "delta": +1, "basis": "many dependents"})

    def rating(l, i):
        return UNDETERMINED if (l is None or i is None) else cfg.rating_for(l * i)

    inh = rating(L, I)
    # ---- residual: controls only when evidenced ----------------------------------------------------------------
    red = 0
    applied = []
    for c in inp.controls:
        if c.claimed and c.evidenced and c.effectiveness in cfg.control_effect:
            red += cfg.control_effect[c.effectiveness]
            applied.append({"control_id": c.control_id, "name": c.name, "effectiveness": c.effectiveness,
                            "evidence_ids": c.evidence_ids})
    red = min(red, cfg.control_max_total_reduction)
    rL = None if L is None else _clamp(L - red)
    rI = I
    res = rating(rL, rI)
    applied_ids = {x["control_id"] for x in applied}
    steps.append({"step": "control_reduction", "levels": red if L is not None else 0, "controls_applied": applied,
                  "controls_not_applied": [{"control_id": c.control_id, "name": c.name,
                                            "reason": "effectiveness not evidenced" if not c.evidenced else
                                            ("not claimed" if not c.claimed else f"effectiveness={c.effectiveness}")}
                                           for c in inp.controls if c.control_id not in applied_ids]})

    # ---- escalation -------------------------------------------------------------------------------------------
    order = cfg.ordered_ratings()
    known_assets = [a for a in inp.assets]
    exposure_val = None
    if any(a.exposure == "public" for a in known_assets):
        exposure_val = "public"
    elif known_assets and all(a.exposure in EXPOSURE for a in known_assets):
        exposure_val = max((a.exposure for a in known_assets), key=lambda e: EXPOSURE[e])
    asset_by_id = {a.id: a for a in inp.assets}
    kev_confirmed = any(f.kev and f.status in OPEN_FINDING and f.match_confidence == "high"
                        and asset_by_id.get(f.asset_id, AssetFacts("", "")).deployment_state == "observed_deployed"
                        for f in inp.findings)
    escalations, mandatory = [], False
    for rule in cfg.escalation_rules:
        if not rule.enabled:
            continue
        facts = {"kev_confirmed": kev_confirmed, "exposure": exposure_val, "dims": ds, "order": order,
                 "rating_idx": cfg.rating_index(inh)}
        ok, unknown = _eval_rule(rule, facts)
        if ok:
            target = order[-1] if rule.then.get("min_rating") == HIGHEST else rule.then.get("min_rating")
            if target:
                for name in ("inh", "res"):
                    cur = inh if name == "inh" else res
                    if cur == UNDETERMINED or cfg.rating_index(cur) < cfg.rating_index(target):
                        if name == "inh":
                            inh = target
                        else:
                            res = target
            mandatory |= bool(rule.then.get("mandatory_treatment") or rule.then.get("escalate"))
            escalations.append({"rule_id": rule.id, "name": rule.name, "applied": True, "action": rule.then})
        elif ok is None:
            unc.append({"dimension": "escalation", "reason": f"Escalation rule '{rule.name}' would apply if {unknown} were confirmed; they are unknown."})
            escalations.append({"rule_id": rule.id, "name": rule.name, "applied": False, "pending_unknown": unknown})
    if res != UNDETERMINED and cfg.rating_index(res) >= cfg.rating_index(cfg.mandatory_treatment_min_rating):
        mandatory = True
    range_note = None
    if inh == UNDETERMINED and L is not None:
        range_note = {"if_impact_known": {"min": cfg.rating_for(L * 1), "max": cfg.rating_for(L * 5)}}
        steps.append({"step": "rating_range", **range_note})

    exceeds = None if res == UNDETERMINED else cfg.rating_index(res) > cfg.rating_index(cfg.appetite_max_acceptable_rating)
    acc = None if res == UNDETERMINED else cfg.acceptance_authority.get(res)
    quality = dims["confidence"].basis.split(":")[1].split(" across")[0].strip()
    facts_for_hash = {
        "cfg": cfg.version_label(), "L": L, "I": I, "rL": rL, "inh": inh, "res": res,
        "dims": {k: v.score for k, v in dims.items()}, "esc": [e["rule_id"] for e in escalations if e.get("applied")],
        "unc": sorted(json.dumps(u, sort_keys=True) for u in unc), "ev": sorted(inp.evidence_ids),
        "findings": sorted(f.id for f in inp.findings), "ctl": sorted((c.control_id, c.evidenced, c.effectiveness) for c in inp.controls),
    }
    h = hashlib.sha256(json.dumps(facts_for_hash, sort_keys=True, default=str).encode()).hexdigest()
    return Result(
        likelihood=L, impact=I, inherent_rating=inh, residual_likelihood=rL, residual_impact=rI, residual_rating=res,
        dimensions={k: v.d() for k, v in dims.items()}, uncertainties=unc,
        explanation={"method": "deterministic_matrix_v1", "steps": steps, "matrix_config_version": cfg.version_label(),
                     "formula": "score = likelihood x impact; rating = highest threshold with min_score <= score; "
                                "escalation rules can only raise ratings; controls reduce residual likelihood only when evidenced",
                     "likelihood_label": next((x.label for x in cfg.likelihood_levels if x.level == L), None),
                     "impact_label": next((x.label for x in cfg.impact_levels if x.level == I), None),
                     "rating_range": range_note, "evidence_ids": inp.evidence_ids[:100]},
        escalations=escalations, evidence_quality=quality, mandatory_treatment=mandatory,
        exceeds_appetite=exceeds, acceptance_min_role=acc, input_hash=h)
