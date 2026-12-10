import uuid

from app.ai.egress import ai_available
from app.engines.business_context import ingest
from app.jobs.celery_app import JobContext, register
from app.models import BusinessDocument


@register("business_context.process_document")
def process_document(ctx: JobContext) -> dict:
    doc = ctx.db.get(BusinessDocument, uuid.UUID(ctx.params["document_id"]))
    if not doc or doc.organisation_id != ctx.organisation_id:
        raise ValueError("Document not found")
    out: dict = {}
    try:
        ctx.progress(0.1, "Parsing and chunking")
        out["chunks"] = ingest.parse_and_chunk(ctx.db, ctx.organisation_id, doc)
        ctx.db.commit()
        if ai_available(ctx.db, ctx.organisation_id):
            ctx.progress(0.4, "Embedding")
            out["embedding"] = ingest.embed_document(ctx.db, ctx.organisation_id, doc)
            ctx.db.commit()
            if ctx.params.get("extract", True):
                from app.engines.business_context.extraction import extract_document
                ctx.progress(0.7, "Extracting business context")
                out["extraction"] = extract_document(ctx.db, ctx.organisation_id, doc)
                ctx.db.commit()
        else:
            out["ai"] = "skipped: AI disabled or external transmission not permitted (documents are parsed and keyword-searchable)"
    except Exception:
        ctx.db.rollback()
        doc = ctx.db.get(BusinessDocument, doc.id)
        doc.status = "failed"
        ctx.db.commit()
        raise
    return out


@register("business_context.map_processes")
def map_processes(ctx: JobContext) -> dict:
    from app.engines.business_context.mapping import propose_mappings
    ctx.progress(0.1, "Proposing evidence-backed process-to-asset mappings")
    res = propose_mappings(ctx.db, ctx.organisation_id)
    ctx.db.commit()
    return res


@register("business_context.refresh_missing_information")
def refresh_missing(ctx: JobContext) -> dict:
    from app.engines.business_context.missing_info import refresh_missing_information
    res = refresh_missing_information(ctx.db, ctx.organisation_id)
    ctx.db.commit()
    return res
