"""DB-backed risk assessment: scenario generation, input gathering, append-only assessments, recalculation."""
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.evidence import record_evidence
from app.engines.monitoring.notify import notify
from app.engines.risk_assessment.config import RiskConfig, load_config
from app.engines.risk_assessment.scoring import (
    AssetFacts, ControlFacts, FindingFacts, ProcessFacts, RiskInputs, assess,
)
from app.models import (
    Asset, AssetRelationship, BusinessProcess, ControlAssessment, Evidence, EvidenceLink, LifecycleRecord,
    RiskAssessment, RiskScenario, SecurityControl, SoftwareComponent, VulnerabilityFinding, VulnerabilityRecord,
)

AUTO_PREFIX = "Exploitation of weaknesses in "
UNSUPPORTED = {"eol", "end_all_verified_support", "end_standard_support", "extended_support"}
CLOSED_FINDING = {"resolved", "not_affected", "mitigated", "risk_accepted"}


def root_asset_id(asset: Asset, comp_parent: dict[uuid.UUID, uuid.UUID], by_id: dict[uuid.UUID, Asset]) -> uuid.UUID:
    cur, seen = asset, set()
    while cur.id not in seen:
        seen.add(cur.id)
        pid = comp_parent.get(cur.id) or cur.parent_asset_id
        if not pid or pid not in by_id:
            break
        cur = by_id[pid]
    return cur.id


def _members(db: Session, org: uuid.UUID, root: uuid.UUID, by_id, comp_parent) -> list[Asset]:
    return [a for a in by_id.values() if root_asset_id(a, comp_parent, by_id) == root]


def current_findings(db: Session, org: uuid.UUID, asset_ids: list[uuid.UUID]) -> list[tuple[VulnerabilityFinding, VulnerabilityRecord]]:
    if not asset_ids:
        return []
    rows = db.execute(select(VulnerabilityFinding, VulnerabilityRecord).join(
        VulnerabilityRecord, VulnerabilityRecord.id == VulnerabilityFinding.vulnerability_id).where(
        VulnerabilityFinding.organisation_id == org, VulnerabilityFinding.asset_id.in_(asset_ids)).order_by(
        VulnerabilityFinding.created_at.desc())).all()
    seen, out = set(), []
    for f, v in rows:
        k = (f.asset_id, f.vulnerability_id)
        if k in seen:
            continue
        seen.add(k)
        if f.change_state == "resolved" or f.status in CLOSED_FINDING:
            continue
        out.append((f, v))
    return out


def gather_inputs(db: Session, org: uuid.UUID, scenario: RiskScenario, cfg: RiskConfig) -> RiskInputs:
    ids = [uuid.UUID(i) for i in (scenario.affected_asset_ids or [])]
    assets = list(db.scalars(select(Asset).where(Asset.organisation_id == org, Asset.id.in_(ids)))) if ids else []
    aid = [a.id for a in assets]
    lc = {r.asset_id: r.state for r in db.scalars(select(LifecycleRecord).where(
        LifecycleRecord.organisation_id == org, LifecycleRecord.asset_id.in_(aid), LifecycleRecord.is_current.is_(True)))} if aid else {}
    rels = list(db.scalars(select(AssetRelationship).where(
        AssetRelationship.organisation_id == org, AssetRelationship.review_status != "rejected",
        (AssetRelationship.source_node_id.in_(aid)) | (AssetRelationship.target_node_id.in_(aid))))) if aid else []
    facts = []
    for a in assets:
        deps = {r.source_node_id for r in rels if r.target_node_id == a.id and r.rel_type == "DEPENDS_ON"
                and r.source_node_type != "business_process"}
        touching = any(r.source_node_id == a.id or r.target_node_id == a.id for r in rels
                       if "business_process" not in (r.source_node_type, r.target_node_type))
        facts.append(AssetFacts(id=str(a.id), name=a.name, exposure=a.external_exposure or "unknown",
                                deployment_state=a.deployment_state, lifecycle_state=lc.get(a.id, "unknown"),
                                dependents=len(deps), relationships_known=touching,
                                owner_known=a.business_owner_id is not None))
    # business process mappings: only CONFIRMED ones feed the assessment
    pm = [r for r in rels if r.source_node_type == "business_process" and r.target_node_type == "asset"
          and r.rel_type == "DEPENDS_ON"]
    conf_ids = {r.source_node_id for r in pm if r.review_status == "confirmed"}
    unrev = len({r.id for r in pm if r.review_status == "unreviewed"})
    procs = list(db.scalars(select(BusinessProcess).where(BusinessProcess.organisation_id == org,
                                                          BusinessProcess.id.in_(conf_ids)))) if conf_ids else []
    pf = [ProcessFacts(id=str(p.id), name=p.name, criticality=p.criticality, sensitivity=p.data_sensitivity,
                       is_critical=p.is_critical) for p in procs]
    fr = current_findings(db, org, aid)
    ff = [FindingFacts(id=str(f.id), asset_id=str(f.asset_id), vuln_id=v.primary_id, cvss=v.cvss_score,
                       kev=bool(v.kev_listed), epss=v.epss_score, match_confidence=f.match_confidence,
                       status=f.status) for f, v in fr]
    # controls
    cas = list(db.scalars(select(ControlAssessment).where(
        ControlAssessment.organisation_id == org,
        (ControlAssessment.asset_id.in_(aid)) | (ControlAssessment.asset_id.is_(None) &
         ControlAssessment.control_id.in_([uuid.UUID(c) for c in (scenario.control_ids or [])]))).order_by(
        ControlAssessment.created_at.desc())))
    latest: dict[tuple, ControlAssessment] = {}
    for ca in cas:
        latest.setdefault((ca.control_id, ca.asset_id), ca)
    names = {c.id: c.name for c in db.scalars(select(SecurityControl).where(
        SecurityControl.organisation_id == org, SecurityControl.id.in_([k[0] for k in latest])))} if latest else {}
    cf = []
    for (cid, _), ca in latest.items():
        ev = list(db.scalars(select(Evidence).join(EvidenceLink, EvidenceLink.evidence_id == Evidence.id).where(
            EvidenceLink.organisation_id == org, EvidenceLink.target_type == "control_assessment",
            EvidenceLink.target_id == ca.id, EvidenceLink.relation == "supports",
            Evidence.verification_status != "rejected")))
        cf.append(ControlFacts(control_id=str(cid), name=names.get(cid, str(cid)), claimed=ca.claimed,
                               effectiveness=ca.effectiveness, evidenced=bool(ca.effectiveness_evidenced and ev),
                               evidence_ids=[str(e.id) for e in ev]))
    # evidence on assets/findings
    tgt = [("asset", i) for i in aid] + [("finding", f.id) for f, _ in fr]
    evs = []
    if tgt:
        evs = list(db.scalars(select(Evidence).join(EvidenceLink, EvidenceLink.evidence_id == Evidence.id).where(
            EvidenceLink.organisation_id == org, EvidenceLink.target_id.in_([t[1] for t in tgt]),
            EvidenceLink.target_type.in_(["asset", "finding"]), Evidence.verification_status != "rejected").order_by(
            Evidence.collected_at.desc()).limit(200)))
    uniq = {e.id: e for e in evs}
    return RiskInputs(assets=facts, findings=ff, processes=pf, unreviewed_process_mappings=unrev, controls=cf,
                      evidence_qualities=[e.quality for e in uniq.values()], evidence_ids=[str(i) for i in uniq],
                      critical_process_ids=set(cfg.critical_process_ids))


def assess_scenario(db: Session, org: uuid.UUID, scenario: RiskScenario, cfg: RiskConfig, *, reason: str = "recalculation",
                    force: bool = False, notify_users: bool = True) -> tuple[RiskAssessment, bool]:
    """Append a new assessment iff inputs/outputs changed (history preserved; previous kept with is_current=False)."""
    inp = gather_inputs(db, org, scenario, cfg)
    r = assess(inp, cfg)
    cur = db.scalar(select(RiskAssessment).where(RiskAssessment.organisation_id == org,
                                                 RiskAssessment.scenario_id == scenario.id, RiskAssessment.is_current.is_(True)))
    if cur and not force and (cur.explanation or {}).get("input_hash") == r.input_hash:
        return cur, False
    if cur:
        cur.is_current = False
    expl = dict(r.explanation)
    expl.update({"input_hash": r.input_hash, "reason": reason, "assessed_at": datetime.now(UTC).isoformat(),
                 "mandatory_treatment": r.mandatory_treatment, "exceeds_appetite": r.exceeds_appetite,
                 "acceptance_min_role": r.acceptance_min_role,
                 "previous": ({"inherent_rating": cur.inherent_rating, "residual_rating": cur.residual_rating,
                               "assessment_id": str(cur.id)} if cur else None)})
    ra = RiskAssessment(organisation_id=org, scenario_id=scenario.id, likelihood=r.likelihood, impact=r.impact,
                        inherent_rating=r.inherent_rating, residual_likelihood=r.residual_likelihood,
                        residual_impact=r.residual_impact, residual_rating=r.residual_rating, dimensions=r.dimensions,
                        uncertainties=r.uncertainties, explanation=expl,
                        escalation_rules_applied=[e for e in r.escalations if e.get("applied")] or None,
                        evidence_quality=r.evidence_quality, matrix_config_version=cfg.version_label(), is_current=True)
    db.add(ra)
    db.flush()
    record_evidence(db, organisation_id=org, source_type="risk_engine", source_identifier=f"risk:{scenario.id}",
                    collector="risk_assessment_engine:deterministic_matrix_v1", kind="inference",
                    content={"dimensions": r.dimensions, "likelihood": r.likelihood, "impact": r.impact,
                             "inherent": r.inherent_rating, "residual": r.residual_rating, "input_hash": r.input_hash},
                    quality=r.evidence_quality if r.evidence_quality in ("high", "medium", "low") else "unknown",
                    link_to=[("risk", scenario.id, "supports")])
    if notify_users:
        was_esc = bool(cur and cur.escalation_rules_applied)
        if r.escalations and any(e.get("applied") for e in r.escalations) and not was_esc:
            notify(db, org, "risk.escalated", f"Risk escalated: {scenario.title[:180]}",
                   "; ".join(e["name"] for e in r.escalations if e.get("applied")), target_type="risk",
                   target_id=scenario.id, min_role="approver")
        elif cur and cur.residual_rating != r.residual_rating:
            notify(db, org, "risk.reassessed", f"Risk rating changed: {scenario.title[:180]}",
                   f"{cur.residual_rating} -> {r.residual_rating} ({reason})", target_type="risk", target_id=scenario.id)
    return ra, True


def _scenario_text(root: Asset, members: list[Asset], findings, lifecycle: dict, procs: list[BusinessProcess]) -> dict:
    n_kev = len({v.primary_id for _, v in findings if v.kev_listed})
    parts = []
    if findings:
        parts.append(f"{len({v.primary_id for _, v in findings})} known vulnerabilities recorded against the asset and its components"
                     + (f" ({n_kev} listed in CISA KEV)" if n_kev else ""))
    states = {lifecycle.get(a.id) for a in members} & UNSUPPORTED
    if states:
        parts.append("vendor security support has ended or is ending (lifecycle: " + ", ".join(sorted(states)) + ")")
    return {
        "threat_event": f"A threat actor exploits weaknesses in {root.name}"
                        + (f" {root.version}" if root.version else "") + " to compromise the system.",
        "weakness": "; ".join(parts) or None,
        "consequences": ("Loss of confidentiality, integrity or availability affecting business process(es): "
                         + ", ".join(p.name for p in procs)) if procs else None,
    }


def generate_scenarios(db: Session, org: uuid.UUID, *, asset_ids: list[uuid.UUID] | None = None,
                       scope_id: uuid.UUID | None = None) -> dict:
    """Create/refresh rule-generated scenarios, one per root technology asset (NOT one per finding)."""
    q = select(Asset).where(Asset.organisation_id == org, Asset.status != "retired")
    all_assets = list(db.scalars(q))
    by_id = {a.id: a for a in all_assets}
    comp_parent = {c.asset_id: c.host_or_app_asset_id for c in db.scalars(select(SoftwareComponent).where(
        SoftwareComponent.organisation_id == org)) if c.host_or_app_asset_id}
    groups: dict[uuid.UUID, list[Asset]] = {}
    for a in all_assets:
        groups.setdefault(root_asset_id(a, comp_parent, by_id), []).append(a)
    only = None
    if asset_ids:
        only = {root_asset_id(by_id[i], comp_parent, by_id) for i in asset_ids if i in by_id}
    lcmap = {r.asset_id: r.state for r in db.scalars(select(LifecycleRecord).where(
        LifecycleRecord.organisation_id == org, LifecycleRecord.is_current.is_(True)))}
    existing = [s for s in db.scalars(select(RiskScenario).where(RiskScenario.organisation_id == org))
                if s.title.startswith(AUTO_PREFIX) and s.affected_asset_ids]
    by_root = {uuid.UUID(s.affected_asset_ids[0]): s for s in existing}
    stats = {"created": 0, "updated": 0, "closed": 0}
    touched: list[RiskScenario] = []
    for root_id, members in groups.items():
        if only is not None and root_id not in only:
            continue
        root = by_id[root_id]
        if scope_id and root.scope_id != scope_id:
            continue
        fnd = current_findings(db, org, [m.id for m in members])
        unsupported = any(lcmap.get(m.id) in UNSUPPORTED for m in members)
        sc = by_root.get(root_id)
        if not fnd and not unsupported:
            if sc and sc.status == "open":
                sc.status = "no_longer_applicable"
                stats["closed"] += 1
                touched.append(sc)
            continue
        links = list(db.scalars(select(AssetRelationship).where(
            AssetRelationship.organisation_id == org, AssetRelationship.source_node_type == "business_process",
            AssetRelationship.target_node_type == "asset", AssetRelationship.review_status == "confirmed",
            AssetRelationship.target_node_id.in_([m.id for m in members]))))
        procs = list(db.scalars(select(BusinessProcess).where(
            BusinessProcess.organisation_id == org, BusinessProcess.id.in_([r.source_node_id for r in links])))) if links else []
        txt = _scenario_text(root, members, fnd, lcmap, procs)
        fields = dict(
            title=f"{AUTO_PREFIX}{root.name}"[:512], scope_id=root.scope_id, threat_event=txt["threat_event"], weakness=txt["weakness"],
            consequences=txt["consequences"],
            affected_asset_ids=[str(root_id)] + [str(m.id) for m in members if m.id != root_id],
            finding_ids=[str(f.id) for f, _ in fnd],
            capability_ids=sorted({str(p.capability_id) for p in procs if p.capability_id}) or None,
        )
        if sc is None:
            sc = RiskScenario(organisation_id=org, owner_id=root.business_owner_id, **fields)
            db.add(sc)
            stats["created"] += 1
        else:
            for k, v in fields.items():
                setattr(sc, k, v)
            if sc.status == "no_longer_applicable":
                sc.status = "open"
            if sc.owner_id is None:
                sc.owner_id = root.business_owner_id
            stats["updated"] += 1
        touched.append(sc)
    db.flush()
    return {"stats": stats, "scenarios": touched}


def recalculate(db: Session, org: uuid.UUID, *, scenario_ids: list[uuid.UUID] | None = None,
                asset_ids: list[uuid.UUID] | None = None, regenerate: bool = True, reason: str = "recalculation",
                force: bool = False) -> dict:
    cfg = load_config(db, org)
    gen = {"created": 0, "updated": 0, "closed": 0}
    scenarios: list[RiskScenario]
    if regenerate and not scenario_ids:
        g = generate_scenarios(db, org, asset_ids=asset_ids)
        gen = g["stats"]
        scenarios = [s for s in g["scenarios"] if s.status != "no_longer_applicable"]
        if not asset_ids:  # full recalculation also reassesses manual scenarios
            have = {s.id for s in scenarios}
            scenarios += [s for s in db.scalars(select(RiskScenario).where(RiskScenario.organisation_id == org)) if s.id not in have
                          and s.status not in ("no_longer_applicable", "closed")]
        else:
            have = {s.id for s in scenarios}
            wanted = {str(a) for a in asset_ids}
            scenarios += [s for s in db.scalars(select(RiskScenario).where(RiskScenario.organisation_id == org))
                          if s.id not in have and wanted & set(s.affected_asset_ids or []) and s.status not in ("no_longer_applicable", "closed")]
    else:
        q = select(RiskScenario).where(RiskScenario.organisation_id == org)
        if scenario_ids:
            q = q.where(RiskScenario.id.in_(scenario_ids))
        scenarios = list(db.scalars(q))
    changed = 0
    for s in scenarios:
        _, ch = assess_scenario(db, org, s, cfg, reason=reason, force=force)
        changed += int(ch)
    db.flush()
    return {"scenarios_assessed": len(scenarios), "assessments_appended": changed, "generation": gen,
            "matrix_config_version": cfg.version_label(), "scenario_ids": [str(s.id) for s in scenarios]}
