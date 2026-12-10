"""Read the tenant's graph. Dependency edges point from consumer to prerequisite."""
from collections import defaultdict
from uuid import UUID

import networkx as nx
from sqlalchemy import select

from app.models import (
    Asset,
    AssetRelationship,
    BusinessCapability,
    BusinessOwner,
    BusinessProcess,
    ControlAssessment,
    Evidence,
    EvidenceLink,
    RemediationProject,
    SecurityControl,
    SoftwareComponent,
    VulnerabilityFinding,
    VulnerabilityRecord,
)

ASSET_TYPES = {
    "application": "application", "server": "host", "virtual_machine": "host",
    "host": "host", "service": "service", "cloud_service": "service",
    "runtime": "runtime", "database": "database", "network_zone": "network_zone",
}
ENTITIES = {
    "business_process": BusinessProcess, "business_capability": BusinessCapability,
    "owner": BusinessOwner, "security_control": SecurityControl,
    "remediation_project": RemediationProject,
}
RELATIONSHIPS = {
    "DEPENDS_ON", "DEPLOYED_ON", "COMMUNICATES_WITH", "ACCESSES", "CONTAINS", "SUPPORTS",
    "OWNED_BY", "PROTECTED_BY", "AFFECTED_BY", "REPLACES", "BLOCKS", "REQUIRES",
    "SHARES_CAPABILITY_WITH",
}


def scoped(model, org):
    return select(model).where(model.organisation_id == org)


def evidence_for(db, org, ids):
    result = defaultdict(set)
    for target, evidence in db.execute(
        select(EvidenceLink.target_id, Evidence.id)
        .join(Evidence, Evidence.id == EvidenceLink.evidence_id)
        .where(EvidenceLink.organisation_id == org, Evidence.organisation_id == org,
               EvidenceLink.target_id.in_(ids), Evidence.verification_status != "rejected")
    ):
        result[target].add(str(evidence))
    return result


def load_graph(db, org):
    graph = nx.MultiDiGraph()
    assets = list(db.scalars(scoped(Asset, org)))
    relationships = list(db.scalars(scoped(AssetRelationship, org)))
    components_rows = list(db.scalars(scoped(SoftwareComponent, org)))
    findings = list(db.scalars(scoped(VulnerabilityFinding, org).where(
        VulnerabilityFinding.status.in_(["open", "under_review", "mitigated", "risk_accepted", "unknown"])
    )))
    controls = list(db.scalars(scoped(ControlAssessment, org).where(
        ControlAssessment.effectiveness_evidenced.is_(True), ControlAssessment.effectiveness == "effective",
    )))
    entities = {kind: list(db.scalars(scoped(model, org))) for kind, model in ENTITIES.items()}
    evidence = evidence_for(db, org, [r.id for rows in (
        assets, relationships, findings, controls, components_rows, *entities.values(),
    ) for r in rows])

    for asset in assets:
        graph.add_node(str(asset.id), kind=ASSET_TYPES.get(asset.asset_type, "component"),
                       label=asset.name, asset_type=asset.asset_type, status=asset.status,
                       exposure=asset.external_exposure, evidence_ids=sorted(evidence[asset.id]))
    for kind, rows in entities.items():
        for row in rows:
            graph.add_node(str(row.id), kind=kind, label=row.name, evidence_ids=sorted(evidence[row.id]),
                           criticality=getattr(row, "criticality", None),
                           is_critical=getattr(row, "is_critical", None))
    for record in db.scalars(select(VulnerabilityRecord).where(
        VulnerabilityRecord.id.in_({f.vulnerability_id for f in findings})
    )):
        graph.add_node(str(record.id), kind="vulnerability", label=record.primary_id, evidence_ids=[])

    def edge(source, target, relation, provenance, record, *, key=None, review_status=None, attributes=None):
        if str(source) in graph and str(target) in graph:
            key = key or str(record)
            previous = graph.get_edge_data(str(source), str(target), key, default={})
            strengths = {"inferred": 0, "observed": 1, "manual": 2, "confirmed": 2}
            if strengths.get(previous.get("provenance"), -1) > strengths.get(provenance, -1):
                provenance = previous["provenance"]
            graph.add_edge(str(source), str(target), key=key, rel_type=relation, provenance=provenance,
                           evidence_ids=sorted(evidence[record] | set(previous.get("evidence_ids", []))),
                           review_status=review_status, attributes=attributes or {})

    explicit = {(r.source_node_id, r.target_node_id, r.rel_type) for r in relationships}

    def derived(source, target, relation, provenance, record):
        if (source, target, relation) not in explicit:
            edge(source, target, relation, provenance, record, key=f"{relation}:{source}:{target}")

    for rel in relationships:
        if rel.review_status != "rejected":
            edge(rel.source_node_id, rel.target_node_id, rel.rel_type, rel.provenance, rel.id,
                 review_status=rel.review_status, attributes=rel.attributes)
    for asset in assets:
        if asset.parent_asset_id:
            derived(asset.parent_asset_id, asset.id, "CONTAINS", "observed", asset.id)
        if asset.business_owner_id:
            derived(asset.id, asset.business_owner_id, "OWNED_BY", "observed", asset.id)
    for component in components_rows:
        if component.host_or_app_asset_id:
            derived(component.host_or_app_asset_id, component.asset_id, "CONTAINS",
                    "inferred" if component.declared_only else "observed", component.id)
    for finding in findings:
        derived(finding.asset_id, finding.vulnerability_id, "AFFECTED_BY",
                "observed" if finding.match_confidence == "high" else "inferred", finding.id)
    for process in entities["business_process"]:
        if process.capability_id and process.review_status != "rejected":
            derived(process.id, process.capability_id, "SUPPORTS",
                    "confirmed" if process.review_status == "confirmed" else "inferred", process.id)
    for control in controls:
        derived(control.asset_id, control.control_id, "PROTECTED_BY", "observed", control.id)
    for project in entities["remediation_project"]:
        for prerequisite in project.depends_on or []:
            try:
                derived(project.id, UUID(prerequisite), "REQUIRES", "observed", project.id)
            except (ValueError, TypeError):
                continue
    return graph


def dependency_graph(graph, *, include_inferred=True, include_declarations=True, include_findings=False):
    result = nx.DiGraph()
    result.add_nodes_from(graph.nodes)
    for source, target, data in graph.edges(data=True):
        if not include_inferred and data.get("provenance") == "inferred":
            continue
        attrs = data.get("attributes") or {}
        if not include_declarations and (
            attrs.get("declaration_only") or attrs.get("deployment_state") == "declared"
        ) and data.get("provenance") != "confirmed":
            continue
        relation = data["rel_type"]
        if relation in {"DEPENDS_ON", "DEPLOYED_ON", "ACCESSES", "CONTAINS", "REQUIRES"} or (
            include_findings and relation == "AFFECTED_BY"
        ):
            result.add_edge(source, target)
        elif relation in {"SUPPORTS", "BLOCKS"}:
            result.add_edge(target, source)
    return result


def blast_radius(graph, node, *, include_inferred=True):
    deps = dependency_graph(graph, include_inferred=include_inferred, include_findings=True)
    return nx.ancestors(deps, node) | {node}


def components(graph, cycles_only=False):
    return sorted(
        sorted(group) for group in nx.strongly_connected_components(graph)
        if not cycles_only or len(group) > 1 or any(graph.has_edge(node, node) for node in group)
    )


def ordering(graph):
    condensed = nx.condensation(graph)
    return {
        "groups": [sorted(condensed.nodes[key]["members"])
                   for key in nx.lexicographical_topological_sort(
                       condensed.reverse(copy=False), key=lambda key: min(condensed.nodes[key]["members"])
                   )],
        "cycles": components(graph, cycles_only=True),
    }


def shared_dependencies(graph):
    deps = dependency_graph(graph)
    return [{"node_id": node, "dependents": sorted(deps.predecessors(node))}
            for node in sorted(deps) if deps.in_degree(node) > 1]


def critical_dependencies(graph):
    deps = dependency_graph(graph)
    critical = {node for node, data in graph.nodes(data=True)
                if data.get("is_critical") is True or data.get("criticality") == "critical"}
    impact = defaultdict(set)
    for node in critical:
        for dependency in nx.descendants(deps, node):
            impact[dependency].add(node)
    return [{"node_id": node, "critical_dependents": sorted(impact[node])}
            for node in sorted(impact)]


def payload(graph):
    return {
        "nodes": [{"id": node, "type": data["kind"], "label": data["label"],
                   "position": {"x": (index % 6) * 230, "y": (index // 6) * 115},
                   "data": data} for index, (node, data) in enumerate(sorted(graph.nodes(data=True)))],
        "edges": [{"id": key, "source": source, "target": target, **data, "data": data}
                  for source, target, key, data in sorted(graph.edges(keys=True, data=True))],
    }

