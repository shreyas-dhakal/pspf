from collections import defaultdict
from itertools import combinations

from sqlalchemy import and_, select, union
from sqlalchemy.orm import aliased

from app.engines.dependency_graph.service import (
    blast_radius,
    dependency_graph,
    evidence_for,
    load_graph,
    scoped,
)
from app.engines.optimisation.baseline import UNSUPPORTED, current_rows, within
from app.models import (
    Application,
    Asset,
    AssetRelationship,
    BusinessDocument,
    DocumentChunk,
    Evidence,
    EvidenceLink,
    LifecycleRecord,
    Organisation,
    RationalisationCandidate,
)


def semantic_pairs(db, org, asset_ids):
    """Read linked, already-embedded business document chunks with pgvector cosine distance."""
    if not hasattr(DocumentChunk, "embedding"):
        return {}, "skipped: document embedding model is unavailable"
    app_evidence = union(
        select(EvidenceLink.target_id.label("asset_id"), EvidenceLink.evidence_id).where(
            EvidenceLink.organisation_id == org, EvidenceLink.target_id.in_(asset_ids),
            EvidenceLink.target_type.in_(["asset", "application"]),
        ),
        select(Application.asset_id.label("asset_id"), EvidenceLink.evidence_id)
        .join(EvidenceLink, EvidenceLink.target_id == Application.id)
        .where(Application.organisation_id == org, Application.asset_id.in_(asset_ids),
               EvidenceLink.organisation_id == org, EvidenceLink.target_type == "application"),
        select(AssetRelationship.target_node_id.label("asset_id"), EvidenceLink.evidence_id)
        .join(EvidenceLink, and_(EvidenceLink.target_id == AssetRelationship.id,
                                EvidenceLink.target_type == "process_mapping"))
        .where(AssetRelationship.organisation_id == org, EvidenceLink.organisation_id == org,
               AssetRelationship.target_node_id.in_(asset_ids), AssetRelationship.rel_type == "DEPENDS_ON",
               AssetRelationship.source_node_type == "business_process",
               AssetRelationship.review_status != "rejected"),
    ).cte("app_evidence")
    chunks = (
        select(app_evidence.c.asset_id, DocumentChunk.id.label("chunk_id")).select_from(app_evidence)
        .join(Evidence, Evidence.id == app_evidence.c.evidence_id)
        .join(DocumentChunk, DocumentChunk.id == Evidence.embedding_chunk_id)
        .join(BusinessDocument, BusinessDocument.id == DocumentChunk.document_id)
        .where(Evidence.organisation_id == org,
               DocumentChunk.organisation_id == org, BusinessDocument.organisation_id == org,
               Evidence.verification_status != "rejected", DocumentChunk.embedding.is_not(None))
        .distinct()
        .cte("app_chunks")
    )
    left, right = chunks.alias(), chunks.alias()
    a, b = aliased(DocumentChunk), aliased(DocumentChunk)
    distance = a.embedding.cosine_distance(b.embedding).label("distance")
    inputs = db.scalar(select(left.c.asset_id).limit(1))
    if inputs is None:
        return {}, "skipped: no document embeddings linked to application assets"
    scored = (select(left.c.asset_id, right.c.asset_id, distance).select_from(left)
              .join(right, left.c.asset_id < right.c.asset_id)
              .join(a, a.id == left.c.chunk_id).join(b, b.id == right.c.chunk_id)
              .where(a.organisation_id == org, b.organisation_id == org,
                     a.embedding_model.is_not_distinct_from(b.embedding_model),
                     left.c.chunk_id != right.c.chunk_id, distance <= 0.2)
              .order_by(distance, left.c.asset_id, right.c.asset_id).limit(2000))
    signals = {}
    for l_id, r_id, value in db.execute(scored):
        pair = tuple(sorted((l_id, r_id)))
        signals[pair] = max(signals.get(pair, 0), round(1 - value, 4))
    return signals, "compared linked document chunks using pgvector cosine distance"


def collect(db, org, scope_id):
    apps = {asset.id: asset for asset in db.scalars(within(scoped(Asset, org).where(
        Asset.status != "retired", Asset.asset_type == "application",
    ), Asset, scope_id))}
    application_rows = {row.asset_id: row for row in db.scalars(scoped(Application, org).where(
        Application.asset_id.in_(apps),
    ).order_by(Application.created_at, Application.id))}
    graph = load_graph(db, org)
    deps = dependency_graph(graph)
    lifecycle = current_rows(db, org, LifecycleRecord, "asset_id", [
        asset.id for asset in db.scalars(scoped(Asset, org).where(Asset.status != "retired"))
    ])
    from uuid import UUID

    import networkx as nx

    component_assets = {str(row.id): row for row in db.scalars(scoped(Asset, org).where(
        Asset.status != "retired",
    ))}
    evidence_ids = evidence_for(db, org, [*apps, *[row.id for row in application_rows.values()]])
    capabilities, stacks, shared_deps, impacts, measures = {}, {}, {}, {}, {}
    membership_index = defaultdict(set)
    for key, asset in sorted(apps.items()):
        node = str(key)
        caps = {v for _, v, data in graph.out_edges(node, data=True)
                if data["rel_type"] == "SUPPORTS"
                and graph.nodes[v]["kind"] in {"business_capability", "business_process"}}
        caps.update(v for v, _, data in graph.in_edges(node, data=True)
                    if data["rel_type"] == "DEPENDS_ON"
                    and graph.nodes[v]["kind"] in {"business_capability", "business_process"})
        for capability in tuple(caps):
            caps.update(v for _, v, data in graph.out_edges(capability, data=True)
                        if data["rel_type"] == "SUPPORTS" and graph.nodes[v]["kind"] == "business_capability")
        capabilities[key] = {v for v in caps if graph.nodes[v]["kind"] == "business_capability"}
        shared_deps[key] = nx.descendants(deps, node) & component_assets.keys()
        stack = set()
        for dependency in shared_deps[key]:
            component = component_assets[dependency]
            if component.product_id:
                stack.add(f"product:{component.product_id}")
        app_row = application_rows.get(key)
        if app_row:
            stack.update(f"framework:{item}" for item in app_row.frameworks or [] if isinstance(item, str))
        stacks[key] = stack
        impacts[key] = sorted(blast_radius(graph, node) - {node})
        attributes = asset.attributes or {}
        measures[key] = {field: attributes.get(field) for field in (
            "active_users", "last_used_at", "usage_trend", "maintenance_cost", "cost_currency",
        )}
        for signal in (
            *((f"capability:{value}") for value in capabilities[key]),
            *((f"stack:{value}") for value in stack),
            *((f"dependency:{value}") for value in shared_deps[key]),
        ):
            membership_index[signal].add(key)

    signals, semantic_status = semantic_pairs(db, org, apps)
    pairs = set(signals)
    for group in membership_index.values():
        pairs.update(combinations(sorted(group), 2))

    for key, asset in apps.items():
        # Evidence-linked usage decline or maintenance exposure can merit a single-app review.
        attrs = measures[key]
        if evidence_ids[key] and (attrs["usage_trend"] == "declining" or attrs["maintenance_cost"] is not None):
            pairs.add((key,))

    candidates = []
    for keys in sorted(pairs):
        common = set.intersection(*(capabilities[key] for key in keys)) if len(keys) > 1 else set()
        stack = set.intersection(*(stacks[key] for key in keys)) if len(keys) > 1 else set()
        common_deps = set.intersection(*(shared_deps[key] for key in keys)) if len(keys) > 1 else set()
        databases = sorted(node for node in common_deps if graph.nodes[node]["kind"] == "database")
        unsupported = sorted(node for node in common_deps if UUID(node) in lifecycle
                             and lifecycle[UUID(node)].state in UNSUPPORTED)
        services = sorted(node for node in common_deps if graph.nodes[node]["kind"] == "service")
        evidence = set().union(*(evidence_ids[key] for key in keys),
                               *(evidence_ids[application_rows[key].id] for key in keys if key in application_rows))
        for key in keys:
            for _, node, data in graph.out_edges(str(key), data=True):
                if node in common | common_deps:
                    evidence.update(data["evidence_ids"])
            for process, _, data in graph.in_edges(str(key), data=True):
                if graph.nodes[process]["kind"] == "business_process":
                    evidence.update(data["evidence_ids"])
        candidates.append({
            "application_asset_ids": list(map(str, keys)),
            "signals": {
                "potential_overlap": {"capability_ids": sorted(common), "technology_stack": sorted(stack)},
                "semantic_similarity": signals.get(keys), "semantic_method": semantic_status,
                "shared_database_ids": databases, "shared_service_ids": services,
                "shared_unsupported_dependency_ids": unsupported, "shared_dependency_ids": sorted(common_deps),
                "operational_usage_and_cost": {str(k): measures[k] for k in keys},
                "retirement_blockers": {str(k): impacts[k] for k in keys},
                "potential_operational_impact": "Dependent services and unique capabilities need service-owner review.",
                "evidence_ids": sorted(evidence),
            },
            "unique_capabilities": [
                {"application_asset_id": str(k), "capability_ids": sorted(capabilities[k] - common)} for k in keys
            ],
            "options": ["Compare consolidation destinations", "Assess conditional retirement after dependency clearance"],
            "required_information": [
                "Confirm functional equivalence and unique capabilities",
                "Verify runtime dependencies, utilisation, maintenance cost and records retention",
            ],
            "next_steps": ["Review with business and technology owners", "Verify migration and rollback plans"],
        })
    return candidates, semantic_status


def run_candidates(ctx):
    ctx.progress(0.1, "Comparing application capabilities, dependencies and stack")
    db, org, scope_id = ctx.db, ctx.organisation_id, ctx.job.scope_id
    try:
        db.scalar(select(Organisation).where(Organisation.id == org).with_for_update())
        candidates, semantic_status = collect(db, org, scope_id)
        existing = {tuple(sorted(row.application_asset_ids)): row for row in db.scalars(
            scoped(RationalisationCandidate, org).filter_by(scope_id=scope_id)
            .order_by(RationalisationCandidate.created_at)
        )}
        ids = []
        for candidate in candidates:
            key = tuple(sorted(candidate["application_asset_ids"]))
            row = existing.get(key)
            if row is None:
                row = RationalisationCandidate(organisation_id=org, scope_id=scope_id, **candidate)
                db.add(row)
            elif row.review_status == "candidate":
                for field, value in candidate.items():
                    setattr(row, field, value)
            db.flush()
            ids.append(str(row.id))
        return {"candidate_ids": ids, "semantic_step": semantic_status}
    except Exception:
        db.rollback()
        raise

