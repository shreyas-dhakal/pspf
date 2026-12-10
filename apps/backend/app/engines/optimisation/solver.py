"""CP-SAT selection and scheduling. Schedule offsets are whole weeks, with exclusive ends."""
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_CEILING, Decimal
from typing import Literal
from uuid import UUID

from ortools.sat.python import cp_model
from pydantic import BaseModel, Field, model_validator

SCALE = 1000


class ProjectRules(BaseModel):
    depends_on: list[UUID] = Field(default_factory=list, max_length=200)
    shared_dependencies: list[UUID] = Field(default_factory=list, max_length=200)
    excludes: list[UUID] = Field(default_factory=list, max_length=200)
    teams: list[str] = Field(default_factory=list, max_length=30)
    mandatory: bool = False
    deadline: date | None = None
    maintenance_windows: list[tuple[int, int]] | None = Field(default=None, max_length=520)


class Constraints(BaseModel):
    budget: float = Field(ge=0, le=1e12)
    capacity: float = Field(ge=0, le=1e10, description="Total person-days for the planning horizon")
    horizon_weeks: int = Field(ge=1, le=520)
    max_concurrent: int = Field(ge=1, le=10000)
    start_date: date = Field(default_factory=date.today)
    risk_weight: int = Field(default=1, ge=0, le=1000)
    legacy_weight: int = Field(default=1, ge=0, le=1000)
    maintenance_windows: list[tuple[int, int]] | None = Field(default=None, max_length=520)
    team_concurrency: dict[str, int] = Field(default_factory=dict, max_length=100)
    project_rules: dict[UUID, ProjectRules] = Field(default_factory=dict, max_length=1000)

    @model_validator(mode="after")
    def valid_windows(self):
        windows = [self.maintenance_windows, *(rule.maintenance_windows for rule in self.project_rules.values())]
        if any(not 0 <= start < end <= self.horizon_weeks for group in windows
               for start, end in group or []):
            raise ValueError("Maintenance windows must lie within the planning horizon")
        if any(not 1 <= limit <= 10000 for limit in self.team_concurrency.values()):
            raise ValueError("Team concurrency must be between 1 and 10000")
        if self.start_date.year > 9980:
            raise ValueError("Start date is too late for the planning horizon")
        return self


Scenario = Literal["optimistic", "expected", "conservative"]


@dataclass
class Project:
    key: str
    name: str
    cost: float | None
    effort: float | None
    duration: int | None
    risk: dict[str, float] = field(default_factory=dict)
    legacy_assets: set[str] = field(default_factory=set)
    target_units: set[str] = field(default_factory=set)
    depends_on: set[str] = field(default_factory=set)
    excludes: set[str] = field(default_factory=set)
    teams: set[str] = field(default_factory=set)
    mandatory: bool = False
    deadline_week: int | None = None
    windows: list[tuple[int, int]] | None = None


def covered(model, flags, name):
    if not flags:
        return 0
    value = model.new_bool_var(name)
    model.add_max_equality(value, flags)
    return value


def solve(projects, config: Constraints, *, goals=()):
    model = cp_model.CpModel()
    horizon = config.horizon_weeks
    picked = {p.key: model.new_bool_var(f"select:{p.key}") for p in projects}
    assumptions = {}
    starts, ends, intervals = {}, {}, {}
    unresolved = []

    def constrain(constraint, label, *conditions):
        enabled = model.new_bool_var(label)
        model.add_assumption(enabled)
        constraint.only_enforce_if(enabled, *conditions)
        assumptions[enabled.index] = label

    def cost_units(p):
        # Round requirements up and the available bound down to preserve feasibility.
        return int((Decimal(str(p.cost or 0)) * SCALE).to_integral_value(rounding=ROUND_CEILING))

    def effort_units(p):
        return int((Decimal(str(p.effort or 0)) * SCALE).to_integral_value(rounding=ROUND_CEILING))

    for project in projects:
        key, chosen = project.key, picked[project.key]
        if project.mandatory:
            constrain(model.add(chosen == 1), f"mandatory:{key}")
        missing = [label for label, value in (("cost", project.cost), ("effort", project.effort),
                                             ("duration", project.duration)) if value is None]
        if missing:
            unresolved.append({"project_id": key, "missing": missing})
            constrain(model.add(chosen == 0), f"missing_estimates:{key}")
        duration = project.duration or 1
        start = starts[key] = model.new_int_var(0, horizon, f"start:{key}")
        end = ends[key] = model.new_int_var(0, horizon, f"end:{key}")
        intervals[key] = model.new_optional_interval_var(start, duration, end, chosen, key)
        model.add(start == 0).only_enforce_if(chosen.negated())
        model.add(end == 0).only_enforce_if(chosen.negated())
        if project.deadline_week is not None:
            constrain(model.add(end <= project.deadline_week), f"deadline:{key}", chosen)
        for title, windows in (("org_window", config.maintenance_windows), ("project_window", project.windows)):
            if windows is not None:
                placements = []
                for first, last in windows:
                    if last - first >= duration:
                        in_window = model.new_bool_var(f"{title}:{key}:{first}:{last}")
                        model.add(start >= first).only_enforce_if(in_window)
                        model.add(end <= last).only_enforce_if(in_window)
                        placements.append(in_window)
                constrain(model.add(sum(placements) == chosen), f"{title}:{key}")
    for project in projects:
        key, chosen = project.key, picked[project.key]
        for prerequisite in sorted(project.depends_on):
            if prerequisite not in picked:
                unresolved.append({"project_id": key, "missing_dependency_id": prerequisite})
                constrain(model.add(chosen == 0), f"dependency_missing:{key}:{prerequisite}")
                continue
            constrain(model.add(chosen <= picked[prerequisite]), f"dependency:{key}:{prerequisite}")
            constrain(model.add(ends[prerequisite] <= starts[key]), f"precedence:{key}:{prerequisite}", chosen)
        for excluded in sorted(project.excludes):
            if excluded in picked:
                constrain(model.add(chosen + picked[excluded] <= 1), f"exclusion:{key}:{excluded}")

    cost = sum(cost_units(p) * picked[p.key] for p in projects)
    effort = sum(effort_units(p) * picked[p.key] for p in projects)
    constrain(model.add(cost <= int(Decimal(str(config.budget)) * SCALE)), "budget")
    constrain(model.add(effort <= int(Decimal(str(config.capacity)) * SCALE)), "engineering_capacity")
    model.add_cumulative(list(intervals.values()), [1] * len(intervals), config.max_concurrent)
    for team, limit in sorted(config.team_concurrency.items()):
        team_intervals = [intervals[p.key] for p in projects if team in p.teams]
        model.add_cumulative(team_intervals, [1] * len(team_intervals), limit)

    assets = sorted(set().union(*(p.legacy_assets for p in projects)))
    legacy = sum(covered(model, [picked[p.key] for p in projects if asset in p.legacy_assets], asset)
                 for asset in assets)
    risk_keys = sorted(set().union(*(set(p.risk) for p in projects)))
    risk_units = []
    for risk_id in risk_keys:
        candidates = [(round(p.risk[risk_id] * SCALE), picked[p.key]) for p in projects if risk_id in p.risk]
        benefit = model.new_int_var(0, max(points for points, _ in candidates), f"risk:{risk_id}")
        model.add_max_equality(benefit, [points * chosen for points, chosen in candidates])
        risk_units.append(benefit)

    for goal_id, units, amount, deadline in goals:
        coverage = []
        for unit in sorted(units):
            candidates = []
            for p in projects:
                if unit not in p.legacy_assets | p.target_units:
                    continue
                credited = model.new_bool_var(f"goal:{goal_id}:{unit}:{p.key}")
                model.add(credited <= picked[p.key])
                if deadline is not None:
                    model.add(ends[p.key] <= deadline).only_enforce_if(credited)
                candidates.append(credited)
            coverage.append(covered(model, candidates, f"goal:{goal_id}:{unit}"))
        constrain(model.add(sum(coverage) >= amount), f"target:{goal_id}")

    objective = config.risk_weight * sum(risk_units) + SCALE * config.legacy_weight * legacy
    model.maximize(objective)
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.max_time_in_seconds = 8
    status = solver.solve(model)
    feasible = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    if not feasible:
        core = solver.sufficient_assumptions_for_infeasibility() if status == cp_model.INFEASIBLE else []
        return {
            "status": solver.status_name(status), "objective": None, "selected_ids": [], "schedule": [],
            "unresolved_constraints": [assumptions[index] for index in core] or [
                "Check planning horizon, concurrency and maintenance windows" if status == cp_model.INFEASIBLE
                else "Solver did not establish feasibility within its limits"
            ],
            "unavailable_projects": unresolved,
        }
    best_objective = solver.objective_value
    primary_status = solver.status_name(status)
    if status == cp_model.OPTIMAL:
        # Resolve ties without sacrificing mitigation or elimination value.
        model.add(objective == round(best_objective))
        model.minimize((horizon + 1) * sum(picked.values()) + sum(ends.values()))
        tie_solver = cp_model.CpSolver()
        tie_solver.parameters.num_workers = 1
        tie_solver.parameters.max_time_in_seconds = 3
        if tie_solver.solve(model) in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            solver = tie_solver
    selected = [p for p in projects if solver.value(picked[p.key])]
    schedule = sorted(
        ({"project_id": p.key, "name": p.name, "start_week": solver.value(starts[p.key]),
          "end_week": solver.value(ends[p.key]), "teams": sorted(p.teams),
          "depends_on": sorted(p.depends_on)} for p in selected),
        key=lambda item: (item["start_week"], item["project_id"]),
    )
    forecast = [{"week": 0, "risk_reduction": 0, "legacy_reduction": 0}]
    earned_risk = {}
    eliminated = set()
    by_key = {p.key: p for p in selected}
    for item in sorted(schedule, key=lambda item: item["end_week"]):
        project = by_key[item["project_id"]]
        for risk_id, reduction in project.risk.items():
            earned_risk[risk_id] = max(earned_risk.get(risk_id, 0), round(reduction * SCALE))
        eliminated.update(project.legacy_assets)
        point = {"week": item["end_week"], "risk_reduction": sum(earned_risk.values()) / SCALE,
                 "legacy_reduction": len(eliminated)}
        if forecast[-1]["week"] == point["week"]:
            forecast[-1] = point
        else:
            forecast.append(point)
    return {
        "status": primary_status, "objective": best_objective / SCALE,
        "selected_ids": sorted(p.key for p in selected), "schedule": schedule,
        "cost": solver.value(cost) / SCALE, "engineering_effort": solver.value(effort) / SCALE,
        "risk_reduction": solver.value(sum(risk_units)) / SCALE, "legacy_reduction": solver.value(legacy),
        "legacy_asset_ids": sorted(set().union(*(p.legacy_assets for p in selected))),
        "unresolved_constraints": [], "unavailable_projects": unresolved, "forecast": forecast,
    }

