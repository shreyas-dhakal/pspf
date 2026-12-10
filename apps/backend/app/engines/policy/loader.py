"""Seeds PolicyFramework / PolicyVersion / PolicyRequirement from knowledge/frameworks/*.json (idempotent).

CLI:  python -m app.engines.policy.loader
Also invoked lazily by the policies API (`ensure_seeded`).
"""
import hashlib
import json
from datetime import date
from pathlib import Path

from sqlalchemy import text, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import PolicyFramework, PolicyRequirement, PolicyVersion

OBLIGATIONS = {"mandatory", "recommendation", "org_policy", "product_recommendation"}


def frameworks_dir() -> Path:
    cands = [Path(get_settings().knowledge_root) / "frameworks",
             Path(__file__).resolve().parents[5] / "knowledge" / "frameworks", Path("/app/knowledge/frameworks")]
    for c in cands:
        if c.is_dir():
            return c
    raise FileNotFoundError(f"knowledge/frameworks not found (tried {[str(c) for c in cands]})")


class FrameworkFileError(ValueError):
    pass


def validate_doc(doc: dict) -> None:
    for k in ("framework", "version", "requirements"):
        if k not in doc:
            raise FrameworkFileError(f"missing '{k}'")
    keys = set()
    for r in doc["requirements"]:
        for f in ("key", "obligation_type", "text", "authoritative_source"):
            if not r.get(f):
                raise FrameworkFileError(f"requirement missing '{f}': {r.get('key')}")
        if r["obligation_type"] not in OBLIGATIONS:
            raise FrameworkFileError(f"bad obligation_type {r['obligation_type']} for {r['key']}")
        if r["key"] in keys:
            raise FrameworkFileError(f"duplicate requirement key {r['key']}")
        keys.add(r["key"])
    for r in doc["requirements"]:
        if r.get("parent_key") and r["parent_key"] not in keys:
            raise FrameworkFileError(f"unknown parent_key {r['parent_key']} for {r['key']}")


def load_document(db: Session, doc: dict, *, set_current: bool = True) -> dict:
    """Upsert one framework document. Returns counts. Caller commits."""
    validate_doc(doc)
    fw, ver = doc["framework"], doc["version"]
    f = db.scalar(select(PolicyFramework).where(PolicyFramework.key == fw["key"]))
    created = {"framework": 0, "version": 0, "requirements": 0, "updated": 0}
    if not f:
        f = PolicyFramework(key=fw["key"], name=fw["name"], jurisdiction=fw.get("jurisdiction"), authority=fw.get("authority"))
        db.add(f)
        db.flush()
        created["framework"] = 1
    else:
        f.name, f.jurisdiction, f.authority = fw["name"], fw.get("jurisdiction"), fw.get("authority")
    h = hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()
    v = db.scalar(select(PolicyVersion).where(PolicyVersion.framework_id == f.id, PolicyVersion.version == ver["version"]))
    if not v:
        v = PolicyVersion(framework_id=f.id, version=ver["version"], is_current=False)
        db.add(v)
        created["version"] = 1
    v.issued_on = date.fromisoformat(ver["issued_on"]) if ver.get("issued_on") else None
    v.source_urls = {"urls": ver.get("source_urls", []), "source_document_sha256": ver.get("source_document_sha256"),
                     "verification_notes": ver.get("verification_notes", [])}
    v.source_hash = h
    db.flush()
    if set_current:
        for other in db.scalars(select(PolicyVersion).where(PolicyVersion.framework_id == f.id, PolicyVersion.id != v.id)):
            other.is_current = False
        v.is_current = True
    existing = {r.requirement_key: r for r in db.scalars(select(PolicyRequirement).where(PolicyRequirement.policy_version_id == v.id))}
    for r in doc["requirements"]:
        row = existing.get(r["key"])
        if not row:
            row = PolicyRequirement(policy_version_id=v.id, requirement_key=r["key"], obligation_type=r["obligation_type"],
                                    text=r["text"], authoritative_source=r["authoritative_source"])
            db.add(row)
            created["requirements"] += 1
        else:
            created["updated"] += 1
        row.obligation_type, row.text, row.authoritative_source = r["obligation_type"], r["text"], r["authoritative_source"]
        row.applicability = {**(r.get("applicability") or {}), "source_section": r.get("source_section")}
        row.required_evidence = r.get("required_evidence")
        row.assessment_method = r.get("assessment_method")
        row.deadline = date.fromisoformat(r["deadline"]) if r.get("deadline") else None
        row.associated_controls = r.get("associated_controls")
        row.responsible_role = r.get("responsible_role")
        row.review_requirement = r.get("review_requirement")
        db.flush()
        existing[r["key"]] = row
    for r in doc["requirements"]:
        existing[r["key"]].parent_id = existing[r["parent_key"]].id if r.get("parent_key") else None
    db.flush()
    return created


def seed_all(db: Session) -> dict:
    out = {}
    for p in sorted(frameworks_dir().glob("*.json")):
        out[p.name] = load_document(db, json.loads(p.read_text()))
    return out


_seeded = False


def ensure_seeded(db: Session) -> None:
    global _seeded
    if _seeded:
        return
    # Serialise concurrent first-requests (and multiple workers) so seeding never races on unique keys.
    db.execute(text("SELECT pg_advisory_xact_lock(727002)"))
    seed_all(db)
    db.commit()
    _seeded = True


if __name__ == "__main__":
    with SessionLocal() as s:
        print(json.dumps(seed_all(s), indent=2))
        s.commit()
