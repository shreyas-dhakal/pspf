"""Small on-disk cache for structured AI results (keyed by org + model + full prompt hash)."""
import hashlib
import json
import uuid
from pathlib import Path

from app.core.config import get_settings


def _path(org: uuid.UUID, key: str) -> Path:
    return Path(get_settings().storage_root) / "ai_cache" / str(org) / f"{key}.json"


def make_key(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode())
        h.update(b"\x00")
    return h.hexdigest()


def get(org: uuid.UUID, key: str) -> dict | None:
    p = _path(org, key)
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return None


def put(org: uuid.UUID, key: str, value: dict) -> None:
    p = _path(org, key)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value))
    except OSError:
        pass  # caching is best-effort
