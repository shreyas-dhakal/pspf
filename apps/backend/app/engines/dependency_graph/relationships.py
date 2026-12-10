
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.core.evidence import record_evidence, validate_evidence_refs
from app.engines.dependency_graph.imports import RelationshipImport, mapped_relationships
from app.engines.dependency_graph.service import load_graph, scoped
from app.models import AssetRelationship, EvidenceLink


def out(row, evidence):
    return {
        "id": str(row.id), "source_node_id": str(row.source_node_id), "source_node_type": row.source_node_type,
        "target_node_id": str(row.target_node_id), "target_node_type": row.target_node_type,
        "rel_type": row.rel_type, "provenance": row.provenance, "review_status": row.review_status,
        "attributes": row.attributes, "evidence_ids": sorted(evidence),
    }


def store(db, org, graph, edge, provenance, detail, source, supplied_evidence=(), actor=None):
    edge.checked()
    source_node = graph.nodes.get(str(edge.source_node_id))
    target_node = graph.nodes.get(str(edge.target_node_id))
    if source_node is None or target_node is None:
        raise HTTPException(404, "Relationship endpoint not found")
    identity = {
        "source_node_id": edge.source_node_id, "target_node_id": edge.target_node_id, "rel_type": edge.rel_type,
    }
    fields = {
        "source_node_type": "asset" if source_node.get("asset_type") else source_node["kind"],
        "target_node_type": "asset" if target_node.get("asset_type") else target_node["kind"], **identity,
    }
    row = db.scalar(scoped(AssetRelationship, org).filter_by(**identity).order_by(
        AssetRelationship.created_at,
    ).limit(1).with_for_update())
    if not row:
        db.execute(insert(AssetRelationship).values(
            organisation_id=org, **fields, provenance=provenance, review_status="unreviewed", attributes=detail,
        ).on_conflict_do_nothing())
        row = db.scalar(scoped(AssetRelationship, org).filter_by(**fields).with_for_update())
    if row.review_status == "unreviewed" and row.provenance == "inferred" and provenance == "observed":
        row.provenance, row.attributes = provenance, detail
    observed = record_evidence(
        db, organisation_id=org, source_type=source, source_identifier=detail["source_identifier"],
        collector="dependency_graph", kind={"confirmed": "assertion", "inferred": "inference"}.get(
            provenance, "observation"),
        content={**edge.model_dump(mode="json"), **detail, "provenance": provenance, "actor": actor},
    )
    attach(db, org, row.id, [observed.id, *supplied_evidence])
    return row


def attach(db, org, row_id, ids, relation="supports"):
    linked = set(db.scalars(select(EvidenceLink.evidence_id).where(
        EvidenceLink.organisation_id == org, EvidenceLink.target_id == row_id,
        EvidenceLink.target_type == "relationship", EvidenceLink.relation == relation,
    )))
    db.add_all([EvidenceLink(organisation_id=org, target_id=row_id, target_type="relationship",
                             evidence_id=evidence_id, relation=relation)
                for evidence_id in set(ids) - linked])


def run_import(ctx):
    ctx.progress(0.1, "Reading relationship declarations")
    db, org = ctx.db, ctx.organisation_id
    body = RelationshipImport.model_validate(ctx.params)
    evidence = validate_evidence_refs(db, org, body.evidence_ids)
    graph = load_graph(db, org)
    missing = []
    imported = set()
    try:
        for edge, provenance, detail in mapped_relationships(body):
            if edge is None:
                missing.append(detail)
                continue
            row = store(db, org, graph, edge, provenance,
                        {**detail, "source_identifier": body.source_identifier}, body.format, evidence)
            imported.add(str(row.id))
    except Exception:
        db.rollback()
        raise
    return {"relationship_ids": sorted(imported), "unmapped_count": len(missing), "unmapped": missing[:100]}

