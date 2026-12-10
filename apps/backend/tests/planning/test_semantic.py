from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from test_integration import organisation

from app.core.db import SessionLocal
from app.core.evidence import record_evidence
from app.engines.rationalisation.service import semantic_pairs
from app.main import app
from app.models import Asset, BusinessDocument, DocumentChunk


@pytest.mark.skipif(not hasattr(DocumentChunk, "embedding"), reason="Requires the A2 embedding migration")
def test_pgvector_candidates_read_linked_same_model_embeddings():
    headers = organisation(TestClient(app), "Semantic test organisation")
    org = UUID(headers["X-Organisation-Id"])
    dimension = DocumentChunk.__table__.c.embedding.type.dim
    with SessionLocal() as db:
        keys = []
        for number in range(3):
            asset = Asset(organisation_id=org, asset_type="application", name=f"Test app {number}",
                          canonical_key=f"test:semantic:{number}")
            document = BusinessDocument(organisation_id=org, title=f"Test document {number}",
                                        storage_key=f"test/{number}", content_hash=f"test-{number}")
            db.add_all([asset, document])
            db.flush()
            values = [0] * dimension
            values[0 if number < 2 else 1] = 1
            chunk = DocumentChunk(organisation_id=org, document_id=document.id, ordinal=0,
                                  embedding=values, embedding_model="test-fixture", text="Test chunk")
            db.add(chunk)
            db.flush()
            evidence = record_evidence(
                db, organisation_id=org, source_type="document", collector="test",
                source_identifier=f"test-doc-{number}", link_to=[("asset", asset.id, "context")],
            )
            evidence.embedding_chunk_id = chunk.id
            keys.append(asset.id)
        db.flush()
        pairs, status = semantic_pairs(db, org, keys)
        assert status.startswith("compared")
        assert pairs == {tuple(sorted(keys[:2])): 1.0}

