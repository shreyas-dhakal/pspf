"""Shared evidence interface. ALL modules create evidence through this API; never insert Evidence rows ad hoc.

Rules (see docs/ARCHITECTURE.md):
- `kind="observation"` is a directly observed fact (scanner output, imported file, advisory record).
- `kind="inference"` is model- or rule-derived and must never be presented as an observed fact.
- Missing evidence is represented by absence, never as "safe".
"""
import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Evidence, EvidenceLink


def content_hash(content: Any) -> str:
    raw = json.dumps(content, sort_keys=True, default=str).encode()
    return hashlib.sha256(raw).hexdigest()


def record_evidence(
    db: Session,
    *,
    organisation_id: uuid.UUID,
    source_type: str,
    source_identifier: str,
    collector: str,
    content: dict | None = None,
    text_excerpt: str | None = None,
    kind: str = "observation",
    source_location: str | None = None,
    source_version: str | None = None,
    quality: str = "unknown",
    file_paths: list[str] | None = None,
    reference_ids: list[str] | None = None,
    scope_id: uuid.UUID | None = None,
    data_source_id: uuid.UUID | None = None,
    collected_at: datetime | None = None,
    link_to: list[tuple[str, uuid.UUID, str]] | None = None,
) -> Evidence:
    """Create (idempotent on org+hash+source_identifier) an evidence record and optional links.
    `link_to` entries are (target_type, target_id, relation)."""
    h = content_hash({"c": content, "t": text_excerpt, "s": source_identifier})
    existing = db.scalar(
        select(Evidence).where(
            Evidence.organisation_id == organisation_id,
            Evidence.content_hash == h,
            Evidence.source_identifier == source_identifier,
        )
    )
    ev = existing or Evidence(
        organisation_id=organisation_id,
        kind=kind,
        source_type=source_type,
        source_identifier=source_identifier,
        source_location=source_location,
        source_version=source_version,
        collected_at=collected_at or datetime.now(UTC),
        content=content,
        text_excerpt=text_excerpt,
        content_hash=h,
        collector=collector,
        quality=quality,
        file_paths=file_paths,
        reference_ids=reference_ids,
        scope_id=scope_id,
        data_source_id=data_source_id,
    )
    if not existing:
        db.add(ev)
        db.flush()
    for target_type, target_id, relation in link_to or []:
        db.add(EvidenceLink(organisation_id=organisation_id, evidence_id=ev.id,
                            target_type=target_type, target_id=target_id, relation=relation))
    return ev


def validate_evidence_refs(db: Session, organisation_id: uuid.UUID, ids: list[str]) -> list[uuid.UUID]:
    """Reject model-supplied evidence ids that do not exist in this organisation. Raises ValueError."""
    parsed = [uuid.UUID(i) for i in ids]
    found = set(db.scalars(select(Evidence.id).where(Evidence.organisation_id == organisation_id,
                                                      Evidence.id.in_(parsed))))
    missing = [str(i) for i in parsed if i not in found]
    if missing:
        raise ValueError(f"Unsupported evidence references: {missing}")
    return parsed
