"""document_chunks.embedding vector(N) (risk-policy agent)

N comes from env EMBEDDING_DIMENSIONS (default 1536 = OpenAI text-embedding-3-small).
The dimension MUST match the model named in OPENAI_EMBEDDING_MODEL. To change model/dimension later,
set EMBEDDING_DIMENSIONS and run `python -m app.engines.business_context.reembed --reset-column`
(drops and recreates the column, then re-embeds chunks).

Revision ID: a2_0002
Revises: 0001
"""
import os

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "a2_0002"
down_revision = "0001"
branch_labels = None
depends_on = None

DIM = int(os.environ.get("EMBEDDING_DIMENSIONS", "1536"))


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("document_chunks", sa.Column("embedding", Vector(DIM), nullable=True))
    op.add_column("document_chunks", sa.Column("embedding_model", sa.String(96), nullable=True))
    # HNSW supports up to 2000 dimensions for the plain vector type.
    if DIM <= 2000:
        op.execute("CREATE INDEX ix_document_chunks_embedding ON document_chunks "
                   "USING hnsw (embedding vector_cosine_ops)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_document_chunks_embedding")
    op.drop_column("document_chunks", "embedding_model")
    op.drop_column("document_chunks", "embedding")
