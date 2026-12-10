from app.engines.optimisation.solver import Constraints, Project, solve


def project(key, **kwargs):
    return Project(key=key, name=key, cost=2, effort=2, duration=1, **kwargs)


def test_budget_dependency_exclusion_and_overlap():
    result = solve([
        project("first", legacy_assets={"shared"}, risk={"risk": 5}),
        project("second", depends_on={"first"}, legacy_assets={"shared"}, risk={"risk": 9}),
        project("alternative", excludes={"second"}, legacy_assets={"different"}, risk={"risk": 1}),
    ], Constraints(budget=4, capacity=5, horizon_weeks=3, max_concurrent=1))
    assert result["selected_ids"] == ["first", "second"]
    assert result["legacy_reduction"] == 1
    assert result["risk_reduction"] == 9
    schedule = {p["project_id"]: p for p in result["schedule"]}
    assert schedule["first"]["end_week"] <= schedule["second"]["start_week"]


def test_infeasibility_identifies_mandate_and_budget():
    result = solve([project("mandatory", mandatory=True)],
                   Constraints(budget=0, capacity=5, horizon_weeks=2, max_concurrent=1))
    assert result["status"] == "INFEASIBLE"
    assert "budget" in result["unresolved_constraints"]
    assert "mandatory:mandatory" in result["unresolved_constraints"]


def test_mitigation_does_not_satisfy_legacy_target():
    result = solve([project("isolation", risk={"r": 12})],
                   Constraints(budget=5, capacity=5, horizon_weeks=2, max_concurrent=1),
                   goals=[("legacy", {"host"}, 1, 2)])
    assert result["status"] == "INFEASIBLE"
    assert "target:legacy" in result["unresolved_constraints"]


def test_maintenance_windows_and_team_capacity_limit_the_schedule():
    result = solve([
        project("a", risk={"risk-a": 2}, teams={"team"}, windows=[(1, 2)]),
        project("b", risk={"risk-b": 5}, teams={"team"}, windows=[(1, 2)]),
    ], Constraints(budget=4, capacity=4, horizon_weeks=2, max_concurrent=2,
                   maintenance_windows=[(1, 2)], team_concurrency={"team": 1}))
    assert result["selected_ids"] == ["b"]
    assert result["schedule"][0]["start_week"] == 1
    assert result["forecast"][-1] == {"week": 2, "risk_reduction": 5, "legacy_reduction": 0}

