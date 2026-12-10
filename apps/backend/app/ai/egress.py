"""Gates for sending data to an external AI provider. All of these must pass; any failure = AI-disabled mode."""
import uuid

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Organisation


def org_ai_settings(db: Session, organisation_id: uuid.UUID) -> dict:
    org = db.get(Organisation, organisation_id)
    return dict((org.settings or {}).get("ai") or {}) if org else {}


def ai_status(db: Session, organisation_id: uuid.UUID) -> dict:
    s = get_settings()
    org = org_ai_settings(db, organisation_id)
    reasons = []
    if not s.ai_enabled:
        reasons.append("AI_ENABLED is false on the server")
    if not s.ai_allow_external_transmission:
        reasons.append("AI_ALLOW_EXTERNAL_TRANSMISSION is false on the server")
    if not org.get("external_transmission_enabled", False):
        reasons.append("External AI transmission is not enabled in this organisation's settings")
    if not s.openai_api_key:
        reasons.append("OPENAI_API_KEY is not configured")
    if not s.openai_model:
        reasons.append("OPENAI_MODEL is not configured")
    return {"available": not reasons, "blocked_reasons": reasons,
            "model_configured": bool(s.openai_model), "embedding_model_configured": bool(s.openai_embedding_model)}


def ai_available(db: Session, organisation_id: uuid.UUID) -> bool:
    return ai_status(db, organisation_id)["available"]
