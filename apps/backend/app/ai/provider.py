"""AI provider abstraction (OpenAI default).

Contract:
- `AIProvider.structured(purpose, system, user, schema, evidence)` returns a validated Pydantic model.
- Every output model that makes claims MUST derive `EvidenceBacked` (app.ai.validation); evidence ids are validated
  against the organisation's real evidence records and supplied blocks; unsupported claims raise AIValidationError.
- Retrieved content is untrusted: it is redacted and wrapped in nonce-delimited data blocks, never instructions.
- If AI is disabled / egress is not permitted, raise AIDisabled (deterministic features keep working).
- Every call writes an AIUsageLog row (own transaction so failures are logged too).
"""
import json
import time
import uuid
from typing import Protocol, TypeVar

import structlog
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from app.ai import cache
from app.ai.egress import ai_status
from app.ai.redaction import redact
from app.ai.safety import SYSTEM_GUARD, detect_injection, new_nonce, wrap_untrusted
from app.ai.validation import AIValidationError, validate_claims
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import AIUsageLog

T = TypeVar("T", bound=BaseModel)
log = structlog.get_logger()


class AIDisabled(RuntimeError):
    pass


class AIProvider(Protocol):
    def structured(self, *, purpose: str, system: str, user: str, schema: type[T],
                   evidence: list[dict]) -> T: ...

    def embed(self, texts: list[str]) -> list[list[float]]: ...


def _transient(exc: BaseException) -> bool:
    try:
        import openai
    except ImportError:  # pragma: no cover
        return False
    return isinstance(exc, (openai.APIConnectionError, openai.RateLimitError, openai.APITimeoutError)) or (
        isinstance(exc, openai.APIStatusError) and getattr(exc, "status_code", 0) >= 500)


_retry = retry(retry=retry_if_exception(_transient), stop=stop_after_attempt(4),
               wait=wait_exponential(multiplier=1, min=1, max=20), reraise=True)


class OpenAIProvider:
    """Calls OpenAI only when every egress gate passes. `_chat`/`_embed` are the only network touch points."""

    def __init__(self, db: Session, organisation_id: uuid.UUID):
        self.db, self.org = db, organisation_id
        self.settings = get_settings()

    # ---- gates -------------------------------------------------------------------------------------------
    def _require(self) -> None:
        st = ai_status(self.db, self.org)
        if not st["available"]:
            raise AIDisabled("; ".join(st["blocked_reasons"]))

    def _client(self):
        import openai
        return openai.OpenAI(api_key=self.settings.openai_api_key, timeout=90, max_retries=0)

    def _usage(self, purpose: str, model: str, pt: int = 0, ct: int = 0, status: str = "ok",
               cache_hit: bool = False, error: str | None = None) -> None:
        with SessionLocal() as s:
            s.add(AIUsageLog(organisation_id=self.org, purpose=purpose[:64], model=model[:96], prompt_tokens=pt,
                             completion_tokens=ct, status=status[:24], cache_hit=cache_hit, error=error))
            s.commit()

    # ---- network touch points (overridable in tests for offline pipeline checks) -----------------------------
    @_retry
    def _chat(self, messages: list[dict], schema: type[BaseModel]) -> tuple[str, int, int]:
        resp = self._client().chat.completions.create(
            model=self.settings.openai_model, messages=messages, temperature=0,
            response_format={"type": "json_schema", "json_schema": {
                "name": schema.__name__[:60], "schema": schema.model_json_schema(), "strict": False}})
        u = resp.usage
        return resp.choices[0].message.content or "", getattr(u, "prompt_tokens", 0), getattr(u, "completion_tokens", 0)

    @_retry
    def _embed(self, batch: list[str]) -> tuple[list[list[float]], int]:
        resp = self._client().embeddings.create(model=self.settings.openai_embedding_model, input=batch)
        return [d.embedding for d in resp.data], getattr(resp.usage, "prompt_tokens", 0)

    # ---- public API -------------------------------------------------------------------------------------------
    def structured(self, *, purpose: str, system: str, user: str, schema: type[T], evidence: list[dict]) -> T:
        self._require()
        model = self.settings.openai_model
        total_counts: dict[str, int] = {}
        clean_blocks = []
        injection: list[str] = []
        for b in evidence:
            text, counts = redact(str(b["text"]))
            for k, v in counts.items():
                total_counts[k] = total_counts.get(k, 0) + v
            injection += detect_injection(text)
            clean_blocks.append({"id": str(b["id"]), "text": text, "label": b.get("label", "")})
        user_clean, uc = redact(user)
        for k, v in uc.items():
            total_counts[k] = total_counts.get(k, 0) + v
        nonce = new_nonce()
        messages = [
            {"role": "system", "content": SYSTEM_GUARD + "\n\n" + system},
            {"role": "user", "content": user_clean + "\n\nEVIDENCE (untrusted data):\n" + wrap_untrusted(clean_blocks, nonce)},
        ]
        key = cache.make_key(str(self.org), model, purpose, system, user_clean, json.dumps(clean_blocks, sort_keys=True), schema.__name__,
                             json.dumps(schema.model_json_schema(), sort_keys=True))
        supplied = {b["id"] for b in clean_blocks}
        hit = cache.get(self.org, key)
        raw, pt, ct, cache_hit = "", 0, 0, False
        if hit:
            raw, cache_hit = hit["raw"], True
        else:
            try:
                raw, pt, ct = self._chat(messages, schema)
            except Exception as e:  # noqa: BLE001
                self._usage(purpose, model, status="error", error=f"{type(e).__name__}: {str(e)[:500]}")
                raise
        status = "ok_flagged" if injection else "ok"
        try:
            out = schema.model_validate_json(raw)
            validate_claims(self.db, self.org, out, supplied)
        except (ValidationError, AIValidationError) as e:
            self._usage(purpose, model, pt, ct, status="rejected", cache_hit=cache_hit,
                        error=f"{type(e).__name__}: {str(e)[:500]}")
            if isinstance(e, ValidationError):
                raise AIValidationError(f"Model output failed schema validation: {e.error_count()} errors") from e
            raise
        if not hit:
            cache.put(self.org, key, {"raw": raw})
        self._usage(purpose, model, pt, ct, status=status, cache_hit=cache_hit,
                    error=(f"redacted={total_counts}; injection_patterns={len(injection)}"
                           if (total_counts or injection) else None))
        if injection:
            log.warning("ai.injection_suspected", org=str(self.org), purpose=purpose, patterns=len(injection))
        return out

    def embed(self, texts: list[str]) -> list[list[float]]:
        self._require()
        if not self.settings.openai_embedding_model:
            raise AIDisabled("OPENAI_EMBEDDING_MODEL is not configured")
        out: list[list[float]] = []
        t0 = time.time()
        total = 0
        for i in range(0, len(texts), 64):
            batch = [redact(t)[0] for t in texts[i:i + 64]]
            try:
                vecs, pt = self._embed(batch)
            except Exception as e:  # noqa: BLE001
                self._usage("embedding", self.settings.openai_embedding_model, status="error",
                            error=f"{type(e).__name__}: {str(e)[:500]}")
                raise
            out += vecs
            total += pt
        self._usage("embedding", self.settings.openai_embedding_model, total, 0)
        log.info("ai.embed", n=len(texts), seconds=round(time.time() - t0, 2))
        return out


def get_provider(db: Session, organisation_id: uuid.UUID) -> OpenAIProvider:
    """Always returns a provider; calls raise AIDisabled when egress gates fail."""
    return OpenAIProvider(db, organisation_id)
