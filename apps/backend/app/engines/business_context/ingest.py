"""Document ingest: store -> parse -> chunk -> evidence -> (optional) embeddings. Retrieval (vector or keyword)."""
import hashlib
import uuid
from pathlib import Path

from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.orm import Session

from app.ai.egress import ai_available
from app.ai.provider import AIDisabled, get_provider
from app.core.config import get_settings
from app.core.evidence import record_evidence
from app.engines.business_context import parsing
from app.models import BusinessDocument, DataSource, DocumentChunk, Evidence


def store_upload(db: Session, org: uuid.UUID, filename: str, data: bytes, *, title: str | None, doc_type: str,
                 scope_id: uuid.UUID | None, user_id: uuid.UUID | None) -> BusinessDocument:
    ext = Path(filename).suffix.lower()
    if ext not in parsing.ALLOWED:
        raise parsing.UnsafeDocument(f"Unsupported file type '{ext}'. Allowed: {sorted(parsing.ALLOWED)}")
    if len(data) > get_settings().max_upload_mb * 1024 * 1024:
        raise parsing.UnsafeDocument("File exceeds the maximum upload size")
    parsing.sniff(ext, data)
    h = hashlib.sha256(data).hexdigest()
    dup = db.scalar(select(BusinessDocument).where(BusinessDocument.organisation_id == org, BusinessDocument.content_hash == h))
    if dup:
        return dup
    key = f"{org}/business_documents/{h}{ext}"
    p = Path(get_settings().storage_root) / key
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    ds = DataSource(organisation_id=org, scope_id=scope_id, kind="document", name=(title or filename)[:255],
                    config={"filename": filename, "size": len(data)}, storage_key=key, content_hash=h)
    db.add(ds)
    db.flush()
    doc = BusinessDocument(organisation_id=org, scope_id=scope_id, data_source_id=ds.id, title=(title or filename)[:512],
                           doc_type=doc_type, storage_key=key, content_hash=h, status="uploaded")
    db.add(doc)
    db.flush()
    return doc


def parse_and_chunk(db: Session, org: uuid.UUID, doc: BusinessDocument) -> int:
    p = Path(get_settings().storage_root) / doc.storage_key
    data = p.read_bytes()
    segs = parsing.parse(Path(doc.storage_key).suffix.lower(), data)
    db.execute(delete(DocumentChunk).where(DocumentChunk.organisation_id == org, DocumentChunk.document_id == doc.id))
    ordinal = 0
    for label, text in segs:
        for c in parsing.chunk(text):
            ch = DocumentChunk(organisation_id=org, document_id=doc.id, ordinal=ordinal, text=c)
            db.add(ch)
            db.flush()
            ev = record_evidence(
                db, organisation_id=org, source_type="document", kind="document",
                source_identifier=f"doc:{doc.id}:chunk:{ordinal}", source_location=f"{doc.title} / {label} / chunk {ordinal}",
                collector="document_parser", text_excerpt=c, quality="unknown", data_source_id=doc.data_source_id,
                scope_id=doc.scope_id, reference_ids=[str(doc.id)])
            ev.embedding_chunk_id = ch.id
            ordinal += 1
    doc.status = "parsed"
    db.flush()
    return ordinal


def embed_document(db: Session, org: uuid.UUID, doc: BusinessDocument) -> dict:
    if not ai_available(db, org):
        return {"embedded": 0, "skipped": "AI disabled or external transmission not permitted"}
    chunks = list(db.scalars(select(DocumentChunk).where(DocumentChunk.organisation_id == org, DocumentChunk.document_id == doc.id,
                                                         DocumentChunk.embedding.is_(None)).order_by(DocumentChunk.ordinal)))
    if not chunks:
        return {"embedded": 0}
    prov = get_provider(db, org)
    vecs = prov.embed([c.text for c in chunks])
    dim = len(vecs[0]) if vecs else 0
    expected = DocumentChunk.embedding.type.dim
    if dim != expected:
        raise RuntimeError(f"Embedding dimension {dim} does not match document_chunks.embedding vector({expected}). "
                           "Set EMBEDDING_DIMENSIONS to the model's dimension and migrate (see migration a2_0002).")
    for c, v in zip(chunks, vecs):
        c.embedding, c.embedding_model = v, get_settings().openai_embedding_model
    doc.status = "embedded"
    return {"embedded": len(chunks)}


def chunk_evidence_ids(db: Session, org: uuid.UUID, doc: BusinessDocument) -> list[tuple[Evidence, DocumentChunk]]:
    return list(db.execute(select(Evidence, DocumentChunk).join(DocumentChunk, DocumentChunk.id == Evidence.embedding_chunk_id).where(
        Evidence.organisation_id == org, DocumentChunk.document_id == doc.id).order_by(DocumentChunk.ordinal)).all())


def search_chunks(db: Session, org: uuid.UUID, query: str, k: int = 8, document_id: uuid.UUID | None = None) -> dict:
    """Vector search when embeddings + AI are available, else keyword search. Always org-scoped."""
    base = select(DocumentChunk).where(DocumentChunk.organisation_id == org)
    if document_id:
        base = base.where(DocumentChunk.document_id == document_id)
    mode = "keyword"
    rows: list[DocumentChunk] = []
    if ai_available(db, org) and db.scalar(select(func.count()).select_from(DocumentChunk).where(
            DocumentChunk.organisation_id == org, DocumentChunk.embedding.is_not(None))):
        try:
            qv = get_provider(db, org).embed([query])[0]
            rows = list(db.scalars(base.where(DocumentChunk.embedding.is_not(None)).order_by(
                DocumentChunk.embedding.cosine_distance(qv)).limit(k)))
            mode = "vector"
        except (AIDisabled, Exception):  # noqa: BLE001  fall back to keyword retrieval
            rows = []
    if not rows:
        terms = [t for t in query.lower().split() if len(t) > 2][:8]
        if terms:
            score = sum(case((func.lower(DocumentChunk.text).like(f"%{t}%"), 1), else_=0) for t in terms)
            rows = list(db.scalars(base.where(or_(*[func.lower(DocumentChunk.text).like(f"%{t}%") for t in terms])).order_by(score.desc()).limit(k)))
    ev = {e.embedding_chunk_id: e for e in db.scalars(select(Evidence).where(
        Evidence.organisation_id == org, Evidence.embedding_chunk_id.in_([r.id for r in rows])))} if rows else {}
    return {"mode": mode, "results": [{"chunk_id": str(r.id), "document_id": str(r.document_id), "ordinal": r.ordinal,
                                       "text": r.text, "evidence_id": str(ev[r.id].id) if r.id in ev else None} for r in rows]}
