from collections import Counter
from datetime import UTC, datetime

from app.engines.dependency_graph.service import dependency_graph, load_graph, scoped
from app.engines.treatment.service import parse_ids
from app.models import (
    Asset,
    LegacyClassification,
    LifecycleRecord,
    RationalisationCandidate,
    RiskAssessment,
    RiskScenario,
)

UNSUPPORTED = {"end_all_verified_support", "eol"}
TARGETS = {
    "unsupported_public_facing": "Reduce unsupported public-facing technology",
    "critical_legacy": "Reduce critical legacy technology",
    "confirmed_legacy": "Reduce overall confirmed legacy asset count",
    "unacceptable_risk": "Reduce unresolved unacceptable risks",
    "shared_unsupported": "Replace shared unsupported dependencies",
    "redundant_technology": "Consolidate redundant technology",
}


def within(query, model, scope_id):
    return query.where(model.scope_id == scope_id) if scope_id is not None else query


def current_rows(db, org, model, subject, ids):
    column = getattr(model, subject)
    return {getattr(row, subject): row for row in db.scalars(
        scoped(model, org).where(model.is_current.is_(True), column.in_(ids))
        .order_by(model.created_at, model.id)
    )}


def measure(db, org, scope_id=None):
    assets = {r.id: r for r in db.scalars(within(
        scoped(Asset, org).where(Asset.status != "retired"), Asset, scope_id))}
    classifications = current_rows(db, org, LegacyClassification, "asset_id", assets)
    lifecycle = current_rows(db, org, LifecycleRecord, "asset_id", assets)
    confirmed = {key for key, r in classifications.items() if r.state == "confirmed_legacy"}
    potential = {key for key, r in classifications.items() if r.state == "potential_legacy"}
    unsupported = {key for key, r in lifecycle.items() if r.state in UNSUPPORTED}
    public = {key for key, asset in assets.items() if asset.external_exposure == "public"}
    graph = load_graph(db, org)
    deps = dependency_graph(graph, include_inferred=False, include_declarations=False)
    critical_context = {node for node, data in graph.nodes(data=True)
                        if data.get("is_critical") is True or data.get("criticality") == "critical"}
    from networkx import descendants
    critical_assets = set().union(*(descendants(deps, node) | {node} for node in critical_context))
    critical = {key for key in confirmed if str(key) in critical_assets}
    shared = {key for key in unsupported if deps.in_degree(str(key)) > 1}
    scenarios = {r.id: r for r in db.scalars(within(
        scoped(RiskScenario, org).where(RiskScenario.status.not_in(["closed", "resolved", "accepted"])),
        RiskScenario, scope_id,
    ))}
    risks = current_rows(db, org, RiskAssessment, "scenario_id", scenarios)
    high = {key for key, r in risks.items() if (r.residual_rating or "").lower() in {"high", "very_high", "critical", "extreme"}}
    unacceptable = {key for key, r in risks.items() if (
        (r.residual_rating or "").lower() == "unacceptable"
        or (r.explanation or {}).get("exceeds_appetite") is True
        or (r.dimensions or {}).get("outside_risk_appetite") is True
    )}
    verified_candidates = list(db.scalars(within(scoped(RationalisationCandidate, org).filter_by(
        review_status="verified",
    ), RationalisationCandidate, scope_id)))
    redundant = {key for candidate in verified_candidates
                 for key in parse_ids((candidate.signals or {}).get("verified_redundant_asset_ids"))
                 if key in assets}
    cohorts = {
        "unsupported_public_facing": unsupported & public, "critical_legacy": critical,
        "confirmed_legacy": confirmed, "unacceptable_risk": unacceptable,
        "shared_unsupported": shared, "redundant_technology": redundant,
    }
    return {
        "captured_at": datetime.now(UTC).isoformat(), "scope_id": str(scope_id) if scope_id else None,
        "methodology_version": "planning-v1",
        "methodology": {
            "assets": "One row per non-retired asset instance in scope. All deployment states are included.",
            "assessment": "Latest current classification per asset. An insufficient-information result counts as assessed.",
            "support": "Current end_all_verified_support or eol. Unknown and conflicting records are tracked separately.",
            "public_critical": "Public inventory exposure and confirmed or observed dependency paths to critical business nodes.",
            "risk": "One open scenario with a current residual assessment. Unacceptability requires explicit appetite evidence.",
            "redundancy": "Counts distinct replacement candidates confirmed redundant by a reviewer.",
        },
        "indicators": {
            "total_discovered_assets": len(assets), "total_assessed_assets": len(classifications),
            "confirmed_legacy_assets": len(confirmed), "potential_legacy_assets": len(potential),
            "unsupported_technology_instances": len(unsupported), "public_facing_legacy_assets": len(public & confirmed),
            "critical_legacy_assets": len(critical), "unresolved_high_priority_risks": len(high),
            "legacy_exposure_by_category": dict(sorted(Counter(assets[key].asset_type for key in confirmed).items())),
            "unknown_support_assets": sum(key not in lifecycle or lifecycle[key].state in {"unknown", "conflicting"}
                                          for key in assets),
            "unknown_exposure_assets": sum(asset.external_exposure == "unknown" for asset in assets.values()),
            "unassessed_open_risks": len(scenarios) - len(risks),
        },
        "target_cohorts": {kind: sorted(map(str, members)) for kind, members in cohorts.items()},
    }


def recorded_reductions(db, org, scope_id, kind, cohort):
    """Credit known changes to original instances. Missing, unassessed or out-of-scope rows give no credit."""
    ids = parse_ids(cohort)
    if not ids:
        return set()
    if kind == "unacceptable_risk":
        risks = {row.id: row for row in db.scalars(within(
            scoped(RiskScenario, org).where(RiskScenario.id.in_(ids)), RiskScenario, scope_id,
        ))}
        assessments = current_rows(db, org, RiskAssessment, "scenario_id", risks)
        return {str(key) for key, row in risks.items() if row.status in {"closed", "resolved"} or (
            key in assessments and (assessments[key].explanation or {}).get("exceeds_appetite") is False
        )}
    assets = {row.id: row for row in db.scalars(within(
        scoped(Asset, org).where(Asset.id.in_(ids)), Asset, scope_id,
    ))}
    retired = {str(key) for key, row in assets.items() if row.status == "retired"}
    if kind in {"confirmed_legacy", "critical_legacy"}:
        assessed = current_rows(db, org, LegacyClassification, "asset_id", assets)
        return retired | {str(key) for key, row in assessed.items() if row.state == "not_legacy"}
    if kind == "unsupported_public_facing":
        lifecycle = current_rows(db, org, LifecycleRecord, "asset_id", assets)
        return retired | {str(key) for key, row in assets.items() if row.external_exposure in {"internal", "isolated"}
                          or (key in lifecycle and lifecycle[key].state in {"supported", "extended_support"})}
    if kind == "shared_unsupported":
        graph = load_graph(db, org)
        return {target for source, target, edge in graph.edges(data=True) if target in retired
                and edge["rel_type"] == "REPLACES" and edge["provenance"] == "confirmed"
                and graph.nodes[source].get("status") == "active"}
    return retired if kind == "redundant_technology" else set()

