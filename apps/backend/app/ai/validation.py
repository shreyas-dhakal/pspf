"""Validation of model output against real evidence. Unsupported references/claims are rejected, never repaired."""
import re
import uuid
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.evidence import validate_evidence_refs
from app.models import Evidence


class AIValidationError(ValueError):
    """Model output failed evidence/claim validation. The output must not be persisted."""


class EvidenceBacked(BaseModel):
    """Base for any model-output item that makes a claim. A claim without evidence is rejected at parse time."""
    evidence_ids: list[str] = Field(min_length=1)
    supporting_quote: str = Field(min_length=3)


def collect_claims(obj: Any) -> list[EvidenceBacked]:
    found: list[EvidenceBacked] = []

    def walk(o: Any):
        if isinstance(o, EvidenceBacked):
            found.append(o)
        if isinstance(o, BaseModel):
            for v in o.__dict__.values():
                walk(v)
        elif isinstance(o, (list, tuple)):
            for v in o:
                walk(v)
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)

    walk(obj)
    return found


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def validate_claims(db: Session, organisation_id: uuid.UUID, output: BaseModel, supplied_ids: set[str],
                    *, require_quote_match: bool = True) -> None:
    """1) every cited id was supplied to the model AND exists in this org; 2) the quote occurs in a cited text."""
    claims = collect_claims(output)
    all_ids = {i for c in claims for i in c.evidence_ids}
    bad_format = []
    for i in all_ids:
        try:
            uuid.UUID(i)
        except ValueError:
            bad_format.append(i)
    if bad_format:
        raise AIValidationError(f"Malformed evidence references: {bad_format}")
    not_supplied = sorted(all_ids - supplied_ids)
    if not_supplied:
        raise AIValidationError(f"Evidence references not provided to the model: {not_supplied}")
    try:
        validate_evidence_refs(db, organisation_id, sorted(all_ids))
    except ValueError as e:
        raise AIValidationError(str(e)) from e
    if require_quote_match and claims:
        rows = db.execute(select(Evidence.id, Evidence.text_excerpt, Evidence.content).where(
            Evidence.organisation_id == organisation_id, Evidence.id.in_([uuid.UUID(i) for i in all_ids]))).all()
        texts = {str(r.id): _norm((r.text_excerpt or "") + " " + str(r.content or "")) for r in rows}
        for c in claims:
            q = _norm(c.supporting_quote)
            if not any(q in texts.get(i, "") for i in c.evidence_ids):
                raise AIValidationError(f"Supporting quote not found in cited evidence: {c.supporting_quote[:80]!r}")
