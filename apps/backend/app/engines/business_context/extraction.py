"""AI structured extraction of business context. Every extracted item carries evidence ids + a verbatim quote that is
verified against the cited chunk text; unsupported items cause the whole output to be rejected (never persisted)."""
import uuid
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.provider import get_provider
from app.ai.validation import EvidenceBacked
from app.core.config import get_settings
from app.engines.business_context.ingest import chunk_evidence_ids
from app.models import (
    BusinessCapability, BusinessDocument, BusinessProcess, EvidenceLink, ExtractedContextItem,
)

Crit = Literal["critical", "high", "medium", "low", "unknown"]


class ExtCapability(EvidenceBacked):
    name: str
    description: str | None = None
    criticality: Crit = "unknown"


class ExtProcess(EvidenceBacked):
    name: str
    capability_name: str | None = None
    description: str | None = None
    criticality: Crit = "unknown"
    data_sensitivity: str = "unknown"
    rto: str | None = None
    rpo: str | None = None
    is_critical: bool | None = None


class ExtOwner(EvidenceBacked):
    name: str
    role: str | None = None
    email: str | None = None
    responsible_for: str | None = None


ItemType = Literal["application_responsibility", "maintenance_constraint", "business_continuity_requirement",
                   "recovery_requirement", "risk_tolerance", "technology_strategy_constraint",
                   "regulatory_obligation", "operational_dependency"]


class ExtItem(EvidenceBacked):
    item_type: ItemType
    statement: str
    subject: str | None = None


class ExtractionResult(BaseModel):
    capabilities: list[ExtCapability] = Field(default_factory=list)
    processes: list[ExtProcess] = Field(default_factory=list)
    owners: list[ExtOwner] = Field(default_factory=list)
    items: list[ExtItem] = Field(default_factory=list)


SYSTEM = (
    "You extract organisation business context from documents for a technology risk platform. "
    "Return JSON matching the schema. Extract ONLY what the evidence blocks explicitly state: business capabilities, "
    "business processes (with stated criticality, data sensitivity, RTO/RPO), system/business owners, application "
    "responsibilities, maintenance constraints (e.g. maintenance windows, freeze periods), business continuity and "
    "recovery requirements, organisational risk tolerance, technology strategy constraints, regulatory obligations "
    "and known operational dependencies. Use 'unknown' for anything not stated; never infer criticality or "
    "sensitivity. Each object must have evidence_ids (the evidence_id values of the blocks it came from) and a "
    "short supporting_quote copied verbatim from one of those blocks. Omit anything you cannot quote."
)


def extract_document(db: Session, org: uuid.UUID, doc: BusinessDocument, *, window: int = 10) -> dict:
    pairs = chunk_evidence_ids(db, org, doc)
    prov = get_provider(db, org)
    model = get_settings().openai_model
    counts = {"capabilities": 0, "processes": 0, "owners": 0, "items": 0}
    for i in range(0, len(pairs), window):
        part = pairs[i:i + window]
        evidence = [{"id": str(e.id), "text": c.text, "label": f"{doc.title} chunk {c.ordinal}"} for e, c in part]
        res = prov.structured(purpose="business_context.extract", system=SYSTEM,
                              user="Extract business context from the evidence blocks below.", schema=ExtractionResult,
                              evidence=evidence)
        _persist(db, org, res, model, counts)
    doc.status = "extracted"
    db.flush()
    return counts


def _link(db, org, ev_ids, target_type, target_id):
    for e in ev_ids:
        db.add(EvidenceLink(organisation_id=org, evidence_id=uuid.UUID(e), target_type=target_type, target_id=target_id,
                            relation="supports"))


def _persist(db: Session, org: uuid.UUID, res: ExtractionResult, model: str, counts: dict) -> None:
    caps = {c.name.lower(): c for c in db.scalars(select(BusinessCapability).where(BusinessCapability.organisation_id == org))}
    procs = {p.name.lower(): p for p in db.scalars(select(BusinessProcess).where(BusinessProcess.organisation_id == org))}
    for c in res.capabilities:
        row = caps.get(c.name.lower())
        if not row:
            row = BusinessCapability(organisation_id=org, name=c.name[:255], description=c.description,
                                     criticality=c.criticality, provenance="inferred", review_status="unreviewed")
            db.add(row)
            db.flush()
            caps[c.name.lower()] = row
            counts["capabilities"] += 1
        _link(db, org, c.evidence_ids, "capability", row.id)
    for p in res.processes:
        row = procs.get(p.name.lower())
        if not row:
            cap = caps.get((p.capability_name or "").lower())
            rec = {k: v for k, v in (("rto", p.rto), ("rpo", p.rpo)) if v} or None
            row = BusinessProcess(organisation_id=org, name=p.name[:255], description=p.description,
                                  capability_id=cap.id if cap else None, criticality=p.criticality,
                                  data_sensitivity=p.data_sensitivity or "unknown", recovery_requirements=rec,
                                  is_critical=p.is_critical, provenance="inferred", review_status="unreviewed")
            db.add(row)
            db.flush()
            procs[p.name.lower()] = row
            counts["processes"] += 1
        _link(db, org, p.evidence_ids, "process", row.id)
    for o in res.owners:
        db.add(ExtractedContextItem(organisation_id=org, item_type="system_owner", model=model,
                                    payload={"name": o.name, "role": o.role, "email": o.email,
                                             "responsible_for": o.responsible_for, "supporting_quote": o.supporting_quote},
                                    evidence_ids=o.evidence_ids))
        counts["owners"] += 1
    for it in res.items:
        db.add(ExtractedContextItem(organisation_id=org, item_type=it.item_type, model=model,
                                    payload={"statement": it.statement, "subject": it.subject,
                                             "supporting_quote": it.supporting_quote}, evidence_ids=it.evidence_ids))
        counts["items"] += 1
