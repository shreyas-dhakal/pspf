from typing import Literal
from uuid import UUID

import networkx as nx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import OrgContext, require_org
from app.engines.dependency_graph.service import (
    blast_radius,
    components,
    critical_dependencies,
    dependency_graph,
    load_graph,
    ordering,
    payload,
    shared_dependencies,
)

router = APIRouter()


@router.get("")
@router.post("/build")
def build(include_inferred: bool = True, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    graph = load_graph(db, ctx.organisation_id)
    if not include_inferred:
        hide_inferences(graph)
    return payload(graph)


def hide_inferences(graph):
    graph.remove_edges_from([(u, v, key) for u, v, key, data in graph.edges(keys=True, data=True)
                             if data["provenance"] == "inferred"])


@router.get("/cycles")
def cycles(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    graph = dependency_graph(load_graph(db, ctx.organisation_id))
    return {"cycles": components(graph, cycles_only=True), "strongly_connected_components": components(graph)}


@router.get("/shared-dependencies")
def shared(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    graph = load_graph(db, ctx.organisation_id)
    return {"shared_dependencies": shared_dependencies(graph), "critical_dependencies": critical_dependencies(graph)}


@router.get("/prerequisite-order")
def prerequisites(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    graph = load_graph(db, ctx.organisation_id)
    projects = [node for node, data in graph.nodes(data=True) if data["kind"] == "remediation_project"]
    return ordering(dependency_graph(graph).subgraph(projects))


@router.get("/nodes/{node_id}")
@router.get("/nodes/{node_id}/{view}")
def node_view(node_id: UUID, view: Literal[
    "neighbours", "upstream", "downstream", "impact", "blast-radius",
] = "neighbours", include_inferred: bool = True, ctx: OrgContext = Depends(require_org()),
              db: Session = Depends(get_db)):
    graph = load_graph(db, ctx.organisation_id)
    node = str(node_id)
    if node not in graph:
        raise HTTPException(404, "Graph node not found")
    if not include_inferred:
        hide_inferences(graph)
    deps = dependency_graph(graph)
    if view == "upstream":
        nodes = nx.descendants(deps, node) | {node}
    elif view == "neighbours":
        nodes = set(graph.successors(node)) | set(graph.predecessors(node)) | {node}
    else:
        nodes = blast_radius(graph, node)
    return {**payload(graph.subgraph(nodes)), "node_id": node, "view": view,
            "affected_systems": sorted(n for n in nodes - {node} if graph.nodes[n].get("asset_type")),
            "affected_business_processes": sorted(n for n in nodes if graph.nodes[n]["kind"] == "business_process"),
            "affected_capabilities": sorted(n for n in nodes if graph.nodes[n]["kind"] == "business_capability")}

