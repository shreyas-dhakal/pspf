from datetime import timedelta
from uuid import UUID

from sqlalchemy import select

from app.engines.dependency_graph.service import scoped
from app.engines.optimisation.baseline import measure, recorded_reductions, within
from app.engines.optimisation.solver import Constraints, Project, solve
from app.engines.treatment.service import parse_ids
from app.models import (
    Asset,
    Organisation,
    ReductionTarget,
    RemediationProject,
    RiskScenario,
    Roadmap,
    RoadmapMilestone,
    TreatmentOption,
)

SCENARIOS = {
    "optimistic": ("effort_low", "cost_low"),
    "expected": ("effort_expected", "cost"),
    "conservative": ("effort_high", "cost_high"),
}
ACTIVE_OPTIONS = ["proposed", "approved", "in_progress"]
ELIMINATING_KINDS = {"replace", "retire", "consolidate"}
BLOCKED_RISK_STATUSES = {"accepted", "closed", "resolved"}


def materialise_projects(db, org, scope_id):
    scenarios = {row.id: row for row in db.scalars(within(scoped(RiskScenario, org).where(
        RiskScenario.status.not_in(BLOCKED_RISK_STATUSES)
    ), RiskScenario, scope_id))}
    options = {row.id: row for row in db.scalars(scoped(TreatmentOption, org).where(
        TreatmentOption.scenario_id.in_(scenarios), TreatmentOption.status.in_(ACTIVE_OPTIONS),
        TreatmentOption.kind != "accept",
    ).order_by(TreatmentOption.id))}
    existing = list(db.scalars(within(scoped(RemediationProject, org), RemediationProject, scope_id)
                               .order_by(RemediationProject.id)))
    by_option = {key: row for row in existing for key in parse_ids(row.option_ids)
                 if len(row.option_ids) == 1}
    for option in options.values():
        if option.id in by_option:
            continue
        row = RemediationProject(
            organisation_id=org, scope_id=scenarios[option.scenario_id].scope_id,
            name=option.description[:255], option_ids=[str(option.id)], status="candidate",
        )
        db.add(row)
        existing.append(row)
    db.flush()
    projects = []
    for row in existing:
        if row.status == "done":
            continue
        if row.option_ids and not parse_ids(row.option_ids) <= options.keys():
            continue
        source = options.get(next(iter(parse_ids(row.option_ids)), None)) if len(row.option_ids or []) == 1 else None
        if source:
            detail = source.details or {}
            row.asset_ids, row.risk_scenario_ids = source.asset_ids, [str(source.scenario_id)]
            row.cost = detail.get("cost_expected")
            row.duration_weeks = detail.get("duration_weeks")
            row.effort_low, row.effort_expected, row.effort_high = (
                source.effort_low, source.effort_expected, source.effort_high,
            )
            row.risk_reduction = source.expected_risk_reduction
            row.legacy_reduction = len(source.asset_ids or []) if source.eliminates_legacy else 0
        projects.append((row, source))
    return projects


def as_solver_projects(db, org, scope_id, rows, mode, config, snapshot):
    project_ids = {row.id for row, _ in rows}
    if set(config.project_rules) - project_ids:
        raise ValueError("Project rules reference a project outside the candidate scope")
    active_assets = {r.id for r in db.scalars(within(scoped(Asset, org).where(
        Asset.status != "retired",
    ), Asset, scope_id))}
    done_ids = set(db.scalars(within(scoped(RemediationProject, org).filter_by(status="done"),
                                    RemediationProject, scope_id).with_only_columns(RemediationProject.id)))
    allowed_risks = set(db.scalars(within(scoped(RiskScenario, org).where(
        RiskScenario.status.not_in(BLOCKED_RISK_STATUSES)
    ), RiskScenario, scope_id).with_only_columns(RiskScenario.id)))
    current_legacy = set(snapshot["target_cohorts"]["confirmed_legacy"])
    effort_field, cost_field = SCENARIOS[mode]
    for row, source in rows:
        rules = config.project_rules.get(row.id)
        project_assets = set(map(str, parse_ids(row.asset_ids) & active_assets))
        risk_ids = set(map(str, parse_ids(row.risk_scenario_ids) & allowed_risks))
        existing_excludes, prerequisites = parse_ids(row.mutually_exclusive_with), parse_ids(row.depends_on)
        teams = set(row.required_teams or [])
        mandatory = row.mandatory
        deadline = row.deadline
        windows = None
        if rules:
            prerequisites.update(rules.depends_on + rules.shared_dependencies)
            existing_excludes.update(rules.excludes)
            teams.update(rules.teams)
            mandatory = mandatory or rules.mandatory
            deadline = min(d for d in (deadline, rules.deadline) if d) if deadline or rules.deadline else None
            windows = rules.maintenance_windows
        if source:
            # Mutually exclusive elimination paths that address the same asset.
            if source.kind in ELIMINATING_KINDS:
                existing_excludes.update(other.id for other, option in rows if option
                                         and option.kind in ELIMINATING_KINDS and other.id != row.id
                                         and set(other.asset_ids or []) & project_assets)
            cost = row.cost if cost_field == "cost" else getattr(source, cost_field)
            deadline = min(d for d in (deadline, source.due_date) if d) if deadline or source.due_date else None
            eliminates = source.kind in ELIMINATING_KINDS and source.eliminates_legacy
        else:
            cost = row.cost
            eliminates = row.legacy_reduction == len(project_assets) and bool(project_assets)
        legacy_assets = project_assets & current_legacy if eliminates else set()
        units = {f"{kind}:{asset_id}" for kind in ("confirmed_legacy", "critical_legacy")
                 for asset_id in legacy_assets}
        if source and source.kind in ELIMINATING_KINDS | {"upgrade"}:
            units.update(f"unsupported_public_facing:{asset_id}" for asset_id in project_assets)
        if source and source.kind == "replace":
            units.update(f"shared_unsupported:{asset_id}" for asset_id in project_assets)
        if source and source.kind == "consolidate":
            units.update(f"redundant_technology:{asset_id}" for asset_id in project_assets)
        remaining = (source.details or {}).get("expected_remaining_risk") if source else None
        if isinstance(remaining, str) and remaining.strip().lower() == "acceptable":
            units.update(f"unacceptable_risk:{risk_id}" for risk_id in risk_ids)
        # An aggregate risk estimate cannot be assigned to multiple risks without allocations.
        risk = {key: row.risk_reduction for key in risk_ids} if (
            row.risk_reduction is not None and len(risk_ids) == 1
        ) else {}
        yield Project(
            key=str(row.id), name=row.name, cost=cost, effort=getattr(row, effort_field),
            duration=row.duration_weeks, risk=risk, legacy_assets=legacy_assets, target_units=units,
            depends_on=set(map(str, prerequisites - done_ids)), excludes=set(map(str, existing_excludes)),
            teams=teams, mandatory=mandatory, windows=windows,
            deadline_week=(deadline - config.start_date).days // 7 if deadline else None,
        )


def goal_rows(db, org, scope_id, ids, config):
    rows = list(db.scalars(scoped(ReductionTarget, org).where(
        ReductionTarget.id.in_(ids),
    ).filter_by(scope_id=scope_id).order_by(ReductionTarget.id)))
    if len(rows) != len(ids):
        raise ValueError("A reduction target is outside the roadmap scope")
    for row in rows:
        if row.target_value is None or row.target_value != int(row.target_value):
            raise ValueError("A reduction target is missing a whole-instance target value")
        cohorts = row.baseline_snapshot.get("target_cohorts", {})
        members = set(cohorts.get(row.kind, []))
        achieved = recorded_reductions(db, org, scope_id, row.kind, members)
        deadline = (row.due_date - config.start_date).days // 7 if row.due_date else None
        outstanding = max(0, int(row.target_value) - len(achieved))
        yield (str(row.id), {f"{row.kind}:{key}" for key in members - achieved}, outstanding, deadline), achieved


def run_optimise(ctx):
    ctx.progress(0.05, "Collecting projects and frozen target cohorts")
    db, org = ctx.db, ctx.organisation_id
    parameters = ctx.params
    config = Constraints.model_validate(parameters["constraints"])
    scope_id = ctx.job.scope_id
    job_key = str(ctx.job.id)
    try:
        db.scalar(select(Organisation).where(Organisation.id == org).with_for_update())
        previous = list(db.scalars(scoped(Roadmap, org).filter_by(scope_id=scope_id)
                                   .where(Roadmap.constraints["job_id"].as_string() == job_key)))
        if previous:
            existing = {row.scenario: str(row.id) for row in previous}
            return {"roadmaps": existing, "roadmap_id": existing[parameters.get("scenario", "expected")]}
        snapshot = measure(db, org, scope_id)
        rows = materialise_projects(db, org, scope_id)
        target_progress = list(goal_rows(db, org, scope_id, parse_ids(parameters.get("target_ids")), config))
        goals = [goal for goal, _ in target_progress]
        results = {}
        for mode in SCENARIOS:
            portfolio = list(as_solver_projects(db, org, scope_id, rows, mode, config, snapshot))
            result = solve(portfolio, config, goals=goals)
            result["baseline_snapshot"] = snapshot
            result["target_progress"] = {
                goal[0]: {"recorded_reductions": len(achieved), "additional_reductions_required": goal[2]}
                for goal, achieved in target_progress
            }
            result["required_approvals"] = [
                {"project_id": str(row.id), "treatment_option_id": str(source.id),
                 "treatment_status": source.status, "required": ["treatment", "project"]}
                for row, source in rows if source and str(row.id) in result["selected_ids"]
            ]
            persisted_constraints = {**parameters["constraints"], "job_id": job_key,
                                     "target_ids": parameters.get("target_ids", [])}
            if parameters.get("horizon_months"):
                persisted_constraints["horizon_months"] = parameters["horizon_months"]
            if parameters.get("risk_tolerance"):
                persisted_constraints["risk_tolerance"] = parameters["risk_tolerance"]
            roadmap = Roadmap(organisation_id=org, scope_id=scope_id, name=parameters["name"],
                              scenario=mode, constraints=persisted_constraints,
                              solver_result=result)
            db.add(roadmap)
            db.flush()
            for item in result["schedule"]:
                db.add(RoadmapMilestone(
                    organisation_id=org, roadmap_id=roadmap.id, project_id=UUID(item["project_id"]),
                    name=item["name"], start_date=config.start_date + timedelta(weeks=item["start_week"]),
                    end_date=config.start_date + timedelta(weeks=item["end_week"]),
                ))
            results[mode] = str(roadmap.id)
        return {"roadmaps": results, "roadmap_id": results[parameters.get("scenario", "expected")]}
    except Exception:
        db.rollback()
        raise

