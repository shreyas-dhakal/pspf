"""Evidence-backed business-process <-> technology-asset mapping.

Stored in `asset_relationships` as (business_process) -DEPENDS_ON-> (asset) with provenance inferred|confirmed|manual and
a review status. Only CONFIRMED mappings feed risk criticality; inferred ones remain visible as uncertainty.
"""
import uuid
from typing import Literal  # noqa: F401

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.ai.provider import get_provider
from app.ai.validation import AIValidationError, EvidenceBacked
from app.core.config import get_settings
from app.engines.business_context.ingest import search_chunks
from app.models import Asset, AssetRelationship, BusinessProcess, Evidence, EvidenceLink


class ProposedMapping(EvidenceBacked):
    process_id: str
    asset_id: str
    rationale: str


class MappingResult(BaseModel):
    mappings: list[ProposedMapping] = Field(default_factory=list)


SYSTEM = (
    "Propose which technology assets support which business processes, using ONLY the evidence blocks. A mapping is "
    "allowed only when an evidence block explicitly connects the process (or its capability) to the asset by name. "
    "Use the exact process_id and asset_id values supplied. Quote the connecting sentence verbatim. "
    "If nothing is explicitly connected, return an empty list."
)


def _norm(s: str) -> str:
    return " ".join(s.lower().split())


def propose_mappings(db: Session, org: uuid.UUID, *, max_assets: int = 300) -> dict:
    procs = list(db.scalars(select(BusinessProcess).where(BusinessProcess.organisation_id == org,
                                                          BusinessProcess.review_status != "rejected")))
    assets = list(db.scalars(select(Asset).where(Asset.organisation_id == org, Asset.status != "retired",
                                                 Asset.asset_type.in_(["application", "server", "database", "virtual_machine",
                                                                       "cloud_service", "third_party_system", "container"])).limit(max_assets)))
    if not procs or not assets:
        return {"proposed": 0, "rejected": 0, "note": "need business processes and assets first"}
    existing = {(r.source_node_id, r.target_node_id) for r in db.scalars(select(AssetRelationship).where(
        AssetRelationship.organisation_id == org, AssetRelationship.source_node_type == "business_process"))}
    prov = get_provider(db, org)
    asset_by_id = {str(a.id): a for a in assets}
    proc_by_id = {str(p.id): p for p in procs}
    proposed = rejected = 0
    for p in procs:
        hits = search_chunks(db, org, f"{p.name} {p.description or ''}", k=6)["results"]
        ev = [{"id": h["evidence_id"], "text": h["text"], "label": "document chunk"} for h in hits if h["evidence_id"]]
        if not ev:
            continue
        # only assets whose name appears somewhere in the retrieved text can be linked
        blob = _norm(" ".join(e["text"] for e in ev))
        cand = [a for a in assets if _norm(a.name) in blob]
        if not cand:
            continue
        user = ("Process: " + p.name + f" (process_id={p.id})\nCandidate assets:\n" +
                "\n".join(f"- asset_id={a.id} name={a.name!r} type={a.asset_type} version={a.version}" for a in cand))
        try:
            res = prov.structured(purpose="business_context.map", system=SYSTEM, user=user, schema=MappingResult, evidence=ev)
        except AIValidationError:
            rejected += 1
            continue
        for m in res.mappings:
            a, pr = asset_by_id.get(m.asset_id), proc_by_id.get(m.process_id)
            if not a or not pr or pr.id != p.id or (pr.id, a.id) in existing:
                rejected += 1
                continue
            cited = _norm(" ".join(e["text"] for e in ev if e["id"] in m.evidence_ids))
            if _norm(a.name) not in cited:
                rejected += 1  # the cited evidence must actually name the asset
                continue
            rel = AssetRelationship(organisation_id=org, source_node_type="business_process", source_node_id=pr.id,
                                    target_node_type="asset", target_node_id=a.id, rel_type="DEPENDS_ON",
                                    provenance="inferred", review_status="unreviewed",
                                    attributes={"rationale": m.rationale, "evidence_ids": m.evidence_ids,
                                                "supporting_quote": m.supporting_quote, "model": get_settings().openai_model})
            db.add(rel)
            db.flush()
            for e in m.evidence_ids:
                db.add(EvidenceLink(organisation_id=org, evidence_id=uuid.UUID(e), target_type="process_mapping",
                                    target_id=rel.id, relation="supports"))
            existing.add((pr.id, a.id))
            proposed += 1
    return {"proposed": proposed, "rejected": rejected}


def review_mapping(db: Session, org: uuid.UUID, rel: AssetRelationship, action: str, *, user_id: uuid.UUID,
                   note: str | None = None, new_asset_id: uuid.UUID | None = None, new_process_id: uuid.UUID | None = None) -> AssetRelationship:
    attrs = dict(rel.attributes or {})
    hist = list(attrs.get("review_history", []))
    hist.append({"action": action, "by": str(user_id), "note": note})
    if action == "confirm":
        rel.review_status, rel.provenance = "confirmed", "confirmed"
    elif action == "reject":
        rel.review_status = "rejected"
    elif action == "modify":
        if new_asset_id:
            if not db.scalar(select(Asset.id).where(Asset.id == new_asset_id, Asset.organisation_id == org)):
                raise ValueError("Asset not found in this organisation")
            rel.target_node_id = new_asset_id
        if new_process_id:
            if not db.scalar(select(BusinessProcess.id).where(BusinessProcess.id == new_process_id, BusinessProcess.organisation_id == org)):
                raise ValueError("Process not found in this organisation")
            rel.source_node_id = new_process_id
        rel.review_status, rel.provenance = "confirmed", "confirmed"  # a human-modified mapping is human-asserted
        attrs["modified_by_human"] = True
    else:
        raise ValueError("action must be confirm|reject|modify")
    attrs["review_history"] = hist
    rel.attributes = attrs
    flag_modified(rel, "attributes")
    return rel
