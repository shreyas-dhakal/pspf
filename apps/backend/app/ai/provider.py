"""AI provider abstraction (OpenAI default). Owned by risk-policy agent; interface fixed here.

Contract:
- `AIProvider.structured(purpose, system, user, schema, evidence)` returns a validated Pydantic model.
- Every output model that makes claims MUST include `evidence_ids`; callers validate them with
  app.core.evidence.validate_evidence_refs and reject unsupported claims.
- Retrieved content is untrusted: wrap in delimited data blocks, never as instructions.
- If settings.ai_enabled is False or ai_allow_external_transmission is False, raise AIDisabled.
- Every call writes an AIUsageLog row.
"""
from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class AIDisabled(RuntimeError):
    pass


class AIProvider(Protocol):
    def structured(self, *, purpose: str, system: str, user: str, schema: type[T],
                   evidence: list[dict]) -> T: ...

    def embed(self, texts: list[str]) -> list[list[float]]: ...
