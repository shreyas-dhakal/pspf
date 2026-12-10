from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import or_, select

from app.core.storage import put_bytes
from app.engines.dependency_graph.service import evidence_for, scoped
from app.engines.optimisation.baseline import current_rows, measure, within
from app.engines.policy.loader import ensure_seeded
from app.engines.reporting.render import render_exports
from app.engines.treatment.service import comparison
from app.models import (
    ApprovalRecord,
    AssessmentScope,
    Asset,
    BusinessOwner,
    DataSource,
    Evidence,
    LegacyClassification,
    LifecycleRecord,
    MissingInformationItem,
    Organisation,
    PolicyFramework,
    PolicyRequirement,
    PolicyVersion,
    RationalisationCandidate,
    ReductionTarget,
    Report,
    RequirementAssessment,
    RiskAssessment,
    RiskScenario,
    Roadmap,
    RoadmapMilestone,
    ScanSnapshot,
    TreatmentOption,
)

TITLES = {
    "legacy_stocktake": "Legacy technology stocktake",
    "technology_inventory": "Technology inventory",
    "risk_register": "Cybersecurity risk register",
    "risk_management_plan": "Legacy technology risk management plan",
    "risk_mitigation_strategy": "Risk mitigation strategy",
    "reduction_targets": "Legacy technology reduction targets",
    "remediation_roadmap": "Prioritised remediation roadmap",
    "rationalisation_assessment": "Technology rationalisation assessment",
    "regulatory_evidence_matrix": "Regulatory requirement evidence matrix",
    "executive_risk_summary": "Executive risk summary",
    "historical_progress": "Historical risk and reduction progress",
    "scope_coverage": "Assessment scope and coverage report",
}
DEFAULT_FRAMEWORK_KEY = "pspf-direction-002-2026"


def default_policy_version_id(db):
    return db.scalar(select(PolicyVersion.id).join(PolicyFramework).where(
        PolicyFramework.key == DEFAULT_FRAMEWORK_KEY, PolicyVersion.is_current.is_(True),
    ).order_by(PolicyVersion.issued_on.desc().nulls_last(), PolicyVersion.created_at.desc(), PolicyVersion.id).limit(1))


def policy_sources(raw):
    urls = raw.get("urls", []) if isinstance(raw, dict) else raw
    return [url for url in urls or [] if isinstance(url, str)] if isinstance(urls, list) else []


def report_requirement_assessments(db, org, scope_id, policy_version_id):
    query = scoped(RequirementAssessment, org).where(RequirementAssessment.is_current.is_(True))
    if policy_version_id:
        query = query.join(PolicyRequirement).where(PolicyRequirement.policy_version_id == policy_version_id)
    if scope_id:
        query = query.where(or_(RequirementAssessment.scope_id == scope_id, RequirementAssessment.scope_id.is_(None)))
    selected = {}
    for row in db.scalars(query.order_by(RequirementAssessment.created_at, RequirementAssessment.id)):
        if scope_id:
            existing = selected.get(row.requirement_id)
            # Refresh writes organisation-wide rows. Prefer the selected scope's own current assessment.
            if existing is None or row.scope_id == scope_id or existing.scope_id is None:
                selected[row.requirement_id] = row
        else:
            selected[(row.requirement_id, row.scope_id)] = row
    return list(selected.values())


def section(title, rows=None, narrative=None):
    return {"title": title, "rows": list(rows or []), "narrative": narrative}


def serial_fields(row, *fields):
    from fastapi.encoders import jsonable_encoder

    return jsonable_encoder({key: getattr(row, key) for key in fields})


def gather(db, org, scope_id, report_type, policy_version_id):
    organisation = db.scalar(select(Organisation).where(Organisation.id == org))
    scope = db.scalar(scoped(AssessmentScope, org).filter_by(id=scope_id)) if scope_id else None
    if organisation is None or (scope_id and scope is None):
        raise ValueError("Report scope could not be resolved")

    def rows(model):
        return list(db.scalars(within(scoped(model, org), model, scope_id).order_by(model.created_at, model.id)))

    assets = rows(Asset)
    risks = rows(RiskScenario)
    asset_ids = [a.id for a in assets]
    risk_ids = [r.id for r in risks]
    classes = current_rows(db, org, LegacyClassification, "asset_id", asset_ids)
    lifecycle = current_rows(db, org, LifecycleRecord, "asset_id", asset_ids)
    assessments = current_rows(db, org, RiskAssessment, "scenario_id", risk_ids)
    options = list(db.scalars(scoped(TreatmentOption, org).where(TreatmentOption.scenario_id.in_(risk_ids))
                              .order_by(TreatmentOption.created_at, TreatmentOption.id)))
    candidates = rows(RationalisationCandidate)
    targets = rows(ReductionTarget)
    roadmaps = rows(Roadmap)
    snapshots = rows(ScanSnapshot)
    sources = rows(DataSource)
    missing = rows(MissingInformationItem)
    policy_version_id = policy_version_id or default_policy_version_id(db)
    requirement_assessments = report_requirement_assessments(db, org, scope_id, policy_version_id)
    requirement_ids = {r.requirement_id for r in requirement_assessments}
    reqs = {r.id: r for r in db.scalars(select(PolicyRequirement).where(
        PolicyRequirement.id.in_(requirement_ids),
    ))}
    policy_ids = {r.policy_version_id for r in reqs.values()} | {
        r.policy_version_id for r in classes.values() if r.policy_version_id
    }
    if policy_version_id:
        policy_ids = {policy_version_id}
    if not policy_ids and report_type == "regulatory_evidence_matrix":
        policy_ids = set(db.scalars(select(PolicyVersion.id).where(PolicyVersion.is_current.is_(True))))
    if report_type == "regulatory_evidence_matrix":
        reqs = {r.id: r for r in db.scalars(select(PolicyRequirement).where(
            PolicyRequirement.policy_version_id.in_(policy_ids),
        ).order_by(PolicyRequirement.requirement_key, PolicyRequirement.id))}
        requirement_assessments = [r for r in requirement_assessments if r.requirement_id in reqs]
    policy_versions = db.execute(
        select(PolicyFramework.name, PolicyVersion.version, PolicyVersion.id, PolicyVersion.source_urls)
        .join(PolicyFramework, PolicyVersion.framework_id == PolicyFramework.id)
        .where(PolicyVersion.id.in_(policy_ids)).order_by(PolicyFramework.name, PolicyVersion.version)
    ).all()
    all_records = [*assets, *classes.values(), *lifecycle.values(), *risks, *assessments.values(), *options,
                   *candidates, *targets, *roadmaps, *requirement_assessments, *sources, *snapshots]
    scoped_links = evidence_for(db, org, [r.id for r in all_records] + list(reqs))
    refs = set().union(*scoped_links.values())
    for item in [*(option.details or {} for option in options), *(c.signals or {} for c in candidates)]:
        for field in ("evidence_ids", "estimate_evidence_ids", "review_evidence_ids"):
            refs.update(ref for ref in item.get(field, []) or [] if isinstance(ref, str))
    from app.engines.treatment.service import parse_ids
    evidence = list(db.scalars(scoped(Evidence, org).where(
        Evidence.id.in_(parse_ids(refs)), Evidence.verification_status != "rejected",
    ).order_by(Evidence.collected_at, Evidence.id)))
    refs = sorted(str(row.id) for row in evidence)
    freshness = {
        "latest_evidence": max((e.collected_at.isoformat() for e in evidence), default=None),
        "latest_asset_observation": max((a.last_seen_at.isoformat() for a in assets if a.last_seen_at), default=None),
        "latest_scan_snapshot": max((s.taken_at.isoformat() for s in snapshots), default=None),
    }
    snapshot = measure(db, org, scope_id)
    inventory = section("Discovered assets", [
        {**serial_fields(a, "id", "name", "asset_type", "version", "deployment_state", "environment",
                          "external_exposure", "status", "last_seen_at"),
         "lifecycle": lifecycle[a.id].state if a.id in lifecycle else None,
         "legacy_status": classes[a.id].state if a.id in classes else None,
         "evidence_ids": sorted(scoped_links[a.id] | scoped_links[classes[a.id].id]) if a.id in classes
         else sorted(scoped_links[a.id])} for a in assets
    ])
    legacy = section("Legacy technology findings", [
        {"asset": asset.name, "asset_id": str(asset.id), **serial_fields(
            classes[asset.id], "state", "explanation", "criteria", "missing_information",
        ), "evidence_ids": sorted(scoped_links[classes[asset.id].id])}
        for asset in assets if asset.id in classes and classes[asset.id].state != "not_legacy"
    ])
    register = section("Risk register", [
        {**serial_fields(r, "id", "title", "threat_event", "weakness", "consequences", "affected_asset_ids",
                          "status", "review_status", "owner_id"),
         "evidence_ids": sorted(scoped_links[r.id] | scoped_links[assessments[r.id].id]) if r.id in assessments
         else sorted(scoped_links[r.id]),
         **(serial_fields(assessments[r.id], "inherent_rating", "residual_rating", "likelihood", "impact",
                          "uncertainties", "matrix_config_version") if r.id in assessments else {
                              "inherent_rating": None, "residual_rating": None,
                          })}
        for r in risks
    ])
    treatments = section("Treatment options", [
        serial_fields(o, "id", "scenario_id", "kind", "description", "asset_ids", "justification",
                      "details", "status", "effort_low", "effort_expected", "effort_high", "cost_low", "cost_high",
                      "expected_risk_reduction", "eliminates_legacy", "owner_id", "due_date")
        for o in options
    ])
    strategy = section("Recommended mitigations", [
        {"risk_scenario_id": str(r.id), "risk": r.title,
         **comparison([option for option in options if option.scenario_id == r.id])} for r in risks
    ])
    roadmap_ids = [r.id for r in roadmaps]
    milestones = list(db.scalars(scoped(RoadmapMilestone, org).where(
        RoadmapMilestone.roadmap_id.in_(roadmap_ids),
    ).order_by(RoadmapMilestone.start_date, RoadmapMilestone.id)))
    roadmap = section("Remediation roadmap", [
        {**serial_fields(row, "id", "name", "scenario", "status", "constraints"),
         "solver_result": {key: value for key, value in (row.solver_result or {}).items()
                           if key not in {"baseline_snapshot", "schedule"}},
         "milestones": [serial_fields(m, "name", "project_id", "start_date", "end_date", "status")
                        for m in milestones if m.roadmap_id == row.id]} for row in roadmaps
    ])
    reduction = section("Reduction targets", [
        serial_fields(t, "kind", "description", "target_value", "due_date", "status", "origin", "baseline_snapshot")
        for t in targets
    ])
    rationalisation = section("Rationalisation strategy", [
        serial_fields(c, "application_asset_ids", "signals", "unique_capabilities", "options",
                      "required_information", "next_steps", "review_status") for c in candidates
    ])
    current_requirements = {(r.requirement_id, r.scope_id): r for r in requirement_assessments}
    matrix_rows = []
    for requirement in reqs.values():
        if report_type == "regulatory_evidence_matrix" and policy_version_id and (
            requirement.policy_version_id != policy_version_id
        ):
            continue
        matching = [assessment for (key, _), assessment in current_requirements.items() if key == requirement.id]
        for assessment in matching or [None]:
            matrix_rows.append({
                **serial_fields(requirement, "requirement_key", "text", "obligation_type", "authoritative_source",
                                "policy_version_id", "required_evidence"),
                "assessment_status": assessment.status if assessment else "not_assessed",
                "scope_id": str(assessment.scope_id) if assessment and assessment.scope_id else None,
                "justification": assessment.justification if assessment else None,
                "evidence_ids": sorted(scoped_links[requirement.id] | (
                    scoped_links[assessment.id] if assessment else set()
                )),
            })
    matrix = section("Requirement and evidence matrix", matrix_rows)
    executive = section("Executive summary", [snapshot["indicators"]])
    scope_section = section("Assessment scope", [
        serial_fields(scope, "id", "name", "description", "scope_definition", "includes_sogs", "status")
    ] if scope else [{"scope": "Organisation-wide report"}])
    coverage = section("Assessment coverage", [snapshot["indicators"]])
    methodology = section("Inventory methodology", [
        {"counting_methodology": snapshot["methodology"], "data_sources": [
            serial_fields(source, "id", "kind", "name", "updated_at") for source in sources
        ]},
    ])
    decisions = section("Outstanding decisions", [
        serial_fields(item, "question", "reason", "target_type", "target_id", "answer")
        for item in missing if item.status == "open"
    ] + [{"treatment_option_id": str(o.id), "decision": o.description} for o in options if o.status == "proposed"])
    reference_section = section("Evidence references", [
        serial_fields(e, "id", "source_type", "source_identifier", "collector", "collected_at",
                      "verification_status") for e in evidence
    ])
    settings = organisation.settings or {}
    sections = {
        "legacy_stocktake": [scope_section, methodology, legacy],
        "technology_inventory": [scope_section, methodology, inventory],
        "risk_register": [scope_section, register, decisions],
        "risk_mitigation_strategy": [register, strategy, treatments, decisions],
        "reduction_targets": [executive, reduction],
        "remediation_roadmap": [reduction, roadmap, decisions],
        "rationalisation_assessment": [scope_section, rationalisation],
        "regulatory_evidence_matrix": [scope_section, matrix],
        "executive_risk_summary": [executive, strategy, reduction, decisions],
        "scope_coverage": [scope_section, coverage, methodology, decisions],
    }
    if report_type == "risk_management_plan":
        responsible_ids = {r.owner_id for r in risks if r.owner_id}
        owners = db.scalars(scoped(BusinessOwner, org).where(BusinessOwner.id.in_(responsible_ids))
                            .order_by(BusinessOwner.name, BusinessOwner.id))
        decision_ids = [r.id for r in [*options, *risks, *roadmaps, *requirement_assessments]]
        approvals = db.scalars(scoped(ApprovalRecord, org).where(ApprovalRecord.target_id.in_(decision_ids))
                               .order_by(ApprovalRecord.created_at, ApprovalRecord.id))
        sections[report_type] = [
            executive, scope_section, methodology, legacy,
            section("Risk methodology", [{"matrix_config_versions": sorted({
                r.matrix_config_version for r in assessments.values() if r.matrix_config_version
            }), "assessment_count": len(assessments)}]),
            register, section("Risk appetite", [{
                "configured_appetite": (settings.get("risk") or {}).get("appetite_max_acceptable_rating")
                or settings.get("risk_appetite"),
                "risks_outside_appetite": len(snapshot["target_cohorts"]["unacceptable_risk"]),
            }]),
            section("Prioritisation strategy", [{
                "roadmap_scenarios": [serial_fields(r, "scenario", "constraints") for r in roadmaps],
                "risk_ratings": snapshot["indicators"]["unresolved_high_priority_risks"],
            }]),
            treatments, strategy, reduction, roadmap, rationalisation,
            section("Responsible owners", [serial_fields(o, "id", "name", "role", "user_id") for o in owners]),
            section("Review schedule", [{"organisation_schedule": settings.get("review_schedule"),
                                         "treatment_due_dates": [serial_fields(o, "id", "due_date")
                                                                 for o in options if o.due_date]}]),
            decisions, section("Approval records", [serial_fields(
                approval, "target_type", "target_id", "decision", "decided_by", "comment", "expires_at", "created_at",
            ) for approval in approvals]),
        ]
    if report_type == "historical_progress":
        risk_history = db.scalars(scoped(RiskAssessment, org).where(RiskAssessment.scenario_id.in_(risk_ids))
                                  .order_by(RiskAssessment.created_at, RiskAssessment.id))
        sections[report_type] = [
            executive,
            section("Historical risk assessments", [
                serial_fields(r, "scenario_id", "created_at", "inherent_rating", "residual_rating", "is_current")
                for r in risk_history
            ]),
            section("Frozen target baselines", [
                serial_fields(t, "kind", "created_at", "target_value", "baseline_snapshot") for t in targets
            ]),
            section("Historical inventory and scanning", [
                serial_fields(s, "taken_at", "asset_count", "finding_count", "diff_from_previous") for s in snapshots
            ]),
        ]
    generated_at = datetime.now(UTC)
    document = {
        "title": TITLES[report_type],
        "header": {
            "organisation": organisation.name, "scope": scope.name if scope else "Organisation-wide",
            "generation_date": generated_at.isoformat(), "data_freshness": freshness,
            "policy_framework_version": [
                {"framework": name, "version": version, "id": str(key), "source_urls": policy_sources(urls)}
                for name, version, key, urls in policy_versions
            ] or None,
            "evidence_references": refs, "assessment_status": {
                "asset_classifications": len(classes), "asset_count": len(assets),
                "current_risk_assessments": len(assessments), "risk_scenarios": len(risks),
                "regulatory_assessments": len(requirement_assessments),
            },
            "approval_status": "draft", "document_version": 1,
            "assumptions_and_unknowns": {
                "unknown_support_asset_count": snapshot["indicators"]["unknown_support_assets"],
                "unknown_exposure_asset_count": snapshot["indicators"]["unknown_exposure_assets"],
                "open_information_requests": sum(item.status == "open" for item in missing),
                "scope_note": "Includes records available in the selected database scope at generation time.",
            },
        },
        "sections": [*sections[report_type], reference_section],
    }
    return document, generated_at, freshness


def run_generate(ctx):
    ctx.progress(0.1, "Collecting report data and evidence")
    db, org, scope_id = ctx.db, ctx.organisation_id, ctx.job.scope_id
    params = ctx.params
    try:
        policy = UUID(params["policy_version_id"]) if params.get("policy_version_id") else default_policy_version_id(db)
        if policy is None:
            # Seeding commits and takes a global advisory lock. Do it before taking the organisation lock.
            ensure_seeded(db)
            policy = default_policy_version_id(db)
        db.scalar(select(Organisation).where(Organisation.id == org).with_for_update())
        result = db.scalar(scoped(Report, org).where(
            Report.content["generation_job_id"].as_string() == str(ctx.job.id),
        ))
        if result:
            return {"report_id": str(result.id), "version": result.version}
        document, generated_at, freshness = gather(db, org, scope_id, params["report_type"], policy)
        report = Report(organisation_id=org, scope_id=scope_id, report_type=params["report_type"],
                        title=params.get("title") or document["title"], generated_at=generated_at,
                        data_freshness=freshness, policy_version_id=policy)
        db.add(report)
        db.flush()
        report.content = {**document, "title": report.title, "family_id": str(report.id),
                          "generation_job_id": str(ctx.job.id)}
        return {"report_id": str(report.id), "version": report.version}
    except Exception:
        db.rollback()
        raise


def run_export(ctx):
    ctx.progress(0.1, "Rendering approved report")
    db, org = ctx.db, ctx.organisation_id
    report_id = UUID(ctx.params["report_id"])
    try:
        report = db.scalar(scoped(Report, org).filter_by(id=report_id).with_for_update())
        if report is None or report.status not in {"approved", "exported"}:
            raise ValueError("The report version must be approved")
        if report.status != "exported" or set(report.storage_keys or {}) != {"pdf", "csv", "json"}:
            exports = render_exports(report.content)
            report.storage_keys = {extension: put_bytes("reports", org, f"{report.id}/report.{extension}", data)
                                   for extension, data in exports.items()}
            report.status = "exported"
        return {"report_id": str(report.id), "version": report.version, "formats": sorted(report.storage_keys)}
    except Exception:
        db.rollback()
        raise
