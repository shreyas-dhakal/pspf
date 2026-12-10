"""CLI: (re)create document_chunks.embedding for the configured EMBEDDING_DIMENSIONS and re-embed all chunks.

  EMBEDDING_DIMENSIONS=3072 python -m app.engines.business_context.reembed --reset-column

Use after changing OPENAI_EMBEDDING_MODEL to one with a different dimension. Per-organisation egress gates still apply:
organisations that do not permit external AI keep keyword-only retrieval.
"""
import os
import sys

from sqlalchemy import select, text

from app.core.db import SessionLocal, engine
from app.engines.business_context.ingest import embed_document
from app.models import BusinessDocument, Organisation


def main(reset: bool) -> None:
    dim = int(os.environ.get("EMBEDDING_DIMENSIONS", "1536"))
    if reset:
        with engine.begin() as c:
            c.execute(text("DROP INDEX IF EXISTS ix_document_chunks_embedding"))
            c.execute(text("ALTER TABLE document_chunks DROP COLUMN IF EXISTS embedding"))
            c.execute(text(f"ALTER TABLE document_chunks ADD COLUMN embedding vector({dim})"))
            c.execute(text("UPDATE document_chunks SET embedding_model = NULL"))
            if dim <= 2000:
                c.execute(text("CREATE INDEX ix_document_chunks_embedding ON document_chunks USING hnsw (embedding vector_cosine_ops)"))
    with SessionLocal() as db:
        for org_id in db.scalars(select(Organisation.id)):
            for doc in db.scalars(select(BusinessDocument).where(BusinessDocument.organisation_id == org_id)):
                print(org_id, doc.id, embed_document(db, org_id, doc))
                db.commit()


if __name__ == "__main__":
    main("--reset-column" in sys.argv)
