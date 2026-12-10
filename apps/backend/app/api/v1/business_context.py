"""Business context: documents, retrieval, capabilities/processes/owners, extracted-item review, process<->asset mapping,
missing-information questions. AI is optional: without it, documents are parsed/keyword-searchable and context is entered manually."""
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.egress import ai_status
from app.core.db import get_db
from app.core.security import OrgContext, require_org
from app.engines.business_context import ingest, mapping, parsing
from app.engines.risk_assessment.apiutil import audit, get_owned, paginate, row
from app.jobs.celery_app import create_job, enqueue
from app.models import (
    Asset, AssetRelationship, AssessmentScope, BusinessCapability, BusinessDocument, BusinessOwner, BusinessProcess,
    DocumentChunk, Evidence, EvidenceLink, ExtractedContextItem, MissingInformationItem,
)

router = APIRouter()
DOC_TYPES = {"business", "architecture", "system_description", "business_continuity", "risk_policy", "maintenance_record",
             "technology_strategy", "application_inventory", "operational", "other"}


@router.get("/status")
def status(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    return {"ai": ai_status(db, ctx.organisation_id), "supported_document_types": sorted(parsing.ALLOWED)}


# ---- documents -----------------------------------------------------------------------------------------------
@router.post("/documents", status_code=202)
async def upload_document(file: UploadFile = File(...), title: str | None = Form(default=None), doc_type: str = Form(default="other"),
                          scope_id: uuid.UUID | None = Form(default=None), extract: bool = Form(default=True),
                          ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    if doc_type not in DOC_TYPES:
        raise HTTPException(422, f"doc_type must be one of {sorted(DOC_TYPES)}")
    if scope_id and not db.scalar(select(AssessmentScope.id).where(AssessmentScope.id == scope_id, AssessmentScope.organisation_id == ctx.organisation_id)):
        raise HTTPException(404, "Scope not found")
    data = await file.read()
    try:
        doc = ingest.store_upload(db, ctx.organisation_id, file.filename or "upload", data, title=title, doc_type=doc_type,
                                  scope_id=scope_id, user_id=ctx.user.id)
    except parsing.UnsafeDocument as e:
        raise HTTPException(422, str(e))
    audit(db, ctx, "business_context.document_upload", "document", doc.id, {"filename": file.filename, "sha256": doc.content_hash})
    db.commit()
    job = create_job(db, ctx.organisation_id, "business_context.process_document", {"document_id": str(doc.id), "extract": extract},
                     idempotency_key=f"doc:{doc.id}:{'x' if extract else 'n'}:{doc.status}", created_by=ctx.user.id)
    enqueue(job)
    return {"job_id": str(job.id), "document_id": str(doc.id)}


@router.get("/documents")
def list_documents(page_no: int = Query(1, alias="page"), page_size: int = 50, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    st = select(BusinessDocument).where(BusinessDocument.organisation_id == ctx.organisation_id).order_by(BusinessDocument.created_at.desc())
    return paginate(db, st, page_no, page_size, lambda r: row(r[0], exclude={"storage_key"}))


@router.get("/documents/{doc_id}")
def get_document(doc_id: uuid.UUID, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    d = get_owned(db, BusinessDocument, doc_id, ctx, "Document")
    n = db.scalar(select(func.count()).select_from(DocumentChunk).where(DocumentChunk.organisation_id == ctx.organisation_id, DocumentChunk.document_id == d.id))
    emb = db.scalar(select(func.count()).select_from(DocumentChunk).where(DocumentChunk.organisation_id == ctx.organisation_id,
                                                                          DocumentChunk.document_id == d.id, DocumentChunk.embedding.is_not(None)))
    return {**row(d, exclude={"storage_key"}), "chunks": n, "embedded_chunks": emb}


@router.post("/documents/{doc_id}/reprocess", status_code=202)
def reprocess(doc_id: uuid.UUID, extract: bool = True, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    d = get_owned(db, BusinessDocument, doc_id, ctx, "Document")
    job = create_job(db, ctx.organisation_id, "business_context.process_document", {"document_id": str(d.id), "extract": extract}, created_by=ctx.user.id)
    enqueue(job)
    return {"job_id": str(job.id)}


@router.get("/documents/{doc_id}/chunks")
def chunks(doc_id: uuid.UUID, page_no: int = Query(1, alias="page"), page_size: int = 50, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    d = get_owned(db, BusinessDocument, doc_id, ctx, "Document")
    st = select(DocumentChunk, Evidence.id).outerjoin(Evidence, Evidence.embedding_chunk_id == DocumentChunk.id).where(
        DocumentChunk.organisation_id == ctx.organisation_id, DocumentChunk.document_id == d.id).order_by(DocumentChunk.ordinal)
    return paginate(db, st, page_no, page_size, lambda r: {"id": str(r[0].id), "ordinal": r[0].ordinal, "text": r[0].text,
                                                           "evidence_id": str(r[1]) if r[1] else None, "embedded": r[0].embedding is not None})


@router.get("/search")
def search(q: str = Query(min_length=2), k: int = Query(8, le=50), document_id: uuid.UUID | None = None,
           ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    return ingest.search_chunks(db, ctx.organisation_id, q, k, document_id)


# ---- manual context entry + review ------------------------------------------------------------------------------
class CapIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    criticality: str = Field(default="unknown", pattern="^(critical|high|medium|low|unknown)$")


class ProcIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    capability_id: uuid.UUID | None = None
    criticality: str = Field(default="unknown", pattern="^(critical|high|medium|low|unknown)$")
    data_sensitivity: str = Field(default="unknown", max_length=32)
    recovery_requirements: dict | None = None
    is_critical: bool | None = None


class OwnerIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    email: str | None = Field(default=None, max_length=320)
    role: str | None = Field(default=None, max_length=128)


class ReviewIn(BaseModel):
    action: str = Field(pattern="^(confirm|reject)$")
    note: str | None = None


@router.get("/capabilities")
def list_caps(review_status: str | None = None, page_no: int = Query(1, alias="page"), page_size: int = 100,
              ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    st = select(BusinessCapability).where(BusinessCapability.organisation_id == ctx.organisation_id).order_by(BusinessCapability.name)
    if review_status:
        st = st.where(BusinessCapability.review_status == review_status)
    return paginate(db, st, page_no, page_size, lambda r: {**row(r[0]), "evidence_count": _ev_count(db, ctx, "capability", r[0].id)})


def _ev_count(db, ctx, t, i):
    return db.scalar(select(func.count()).select_from(EvidenceLink).where(EvidenceLink.organisation_id == ctx.organisation_id,
                                                                          EvidenceLink.target_type == t, EvidenceLink.target_id == i))


@router.post("/capabilities", status_code=201)
def create_cap(body: CapIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    c = BusinessCapability(organisation_id=ctx.organisation_id, provenance="manual", review_status="confirmed", **body.model_dump())
    db.add(c)
    db.flush()
    audit(db, ctx, "business_context.capability_create", "capability", c.id)
    db.commit()
    return row(c)


@router.patch("/capabilities/{cid}")
def update_cap(cid: uuid.UUID, body: CapIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    c = get_owned(db, BusinessCapability, cid, ctx, "Capability")
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    c.provenance, c.review_status = "manual", "confirmed"
    audit(db, ctx, "business_context.capability_update", "capability", c.id)
    db.commit()
    return row(c)


@router.post("/capabilities/{cid}/review")
def review_cap(cid: uuid.UUID, body: ReviewIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    c = get_owned(db, BusinessCapability, cid, ctx, "Capability")
    c.review_status = "confirmed" if body.action == "confirm" else "rejected"
    if body.action == "confirm":
        c.provenance = "confirmed"
    audit(db, ctx, f"business_context.capability_{body.action}", "capability", c.id, {"note": body.note})
    db.commit()
    return row(c)


@router.get("/processes")
def list_procs(review_status: str | None = None, page_no: int = Query(1, alias="page"), page_size: int = 100,
               ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    st = select(BusinessProcess).where(BusinessProcess.organisation_id == ctx.organisation_id).order_by(BusinessProcess.name)
    if review_status:
        st = st.where(BusinessProcess.review_status == review_status)
    return paginate(db, st, page_no, page_size, lambda r: {**row(r[0]), "evidence_count": _ev_count(db, ctx, "process", r[0].id)})


@router.post("/processes", status_code=201)
def create_proc(body: ProcIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    if body.capability_id:
        get_owned(db, BusinessCapability, body.capability_id, ctx, "Capability")
    p = BusinessProcess(organisation_id=ctx.organisation_id, provenance="manual", review_status="confirmed", **body.model_dump())
    db.add(p)
    db.flush()
    audit(db, ctx, "business_context.process_create", "process", p.id)
    db.commit()
    return row(p)


@router.patch("/processes/{pid}")
def update_proc(pid: uuid.UUID, body: ProcIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    p = get_owned(db, BusinessProcess, pid, ctx, "Process")
    if body.capability_id:
        get_owned(db, BusinessCapability, body.capability_id, ctx, "Capability")
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    p.provenance, p.review_status = "manual", "confirmed"
    audit(db, ctx, "business_context.process_update", "process", p.id)
    db.commit()
    return row(p)


@router.post("/processes/{pid}/review")
def review_proc(pid: uuid.UUID, body: ReviewIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    p = get_owned(db, BusinessProcess, pid, ctx, "Process")
    p.review_status = "confirmed" if body.action == "confirm" else "rejected"
    if body.action == "confirm":
        p.provenance = "confirmed"
    audit(db, ctx, f"business_context.process_{body.action}", "process", p.id, {"note": body.note})
    db.commit()
    return row(p)


@router.get("/owners")
def list_owners(ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    return [row(o) for o in db.scalars(select(BusinessOwner).where(BusinessOwner.organisation_id == ctx.organisation_id).order_by(BusinessOwner.name))]


@router.post("/owners", status_code=201)
def create_owner(body: OwnerIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    o = BusinessOwner(organisation_id=ctx.organisation_id, **body.model_dump())
    db.add(o)
    db.flush()
    audit(db, ctx, "business_context.owner_create", "owner", o.id)
    db.commit()
    return row(o)


# ---- extracted items review ----------------------------------------------------------------------------------------
@router.get("/extracted-items")
def list_items(item_type: str | None = None, review_status: str | None = None, page_no: int = Query(1, alias="page"), page_size: int = 100,
               ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    st = select(ExtractedContextItem).where(ExtractedContextItem.organisation_id == ctx.organisation_id).order_by(ExtractedContextItem.created_at.desc())
    if item_type:
        st = st.where(ExtractedContextItem.item_type == item_type)
    if review_status:
        st = st.where(ExtractedContextItem.review_status == review_status)
    return paginate(db, st, page_no, page_size, lambda r: row(r[0]))


class ItemReview(BaseModel):
    action: str = Field(pattern="^(confirm|reject|modify)$")
    payload: dict | None = None
    note: str | None = None


@router.post("/extracted-items/{item_id}/review")
def review_item(item_id: uuid.UUID, body: ItemReview, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    it = get_owned(db, ExtractedContextItem, item_id, ctx, "Item")
    if body.action == "modify":
        if not body.payload:
            raise HTTPException(422, "payload required for modify")
        it.payload = {**it.payload, **body.payload, "modified_by_human": True}
    it.review_status = "rejected" if body.action == "reject" else "confirmed"
    if it.review_status == "confirmed" and it.item_type == "system_owner":
        pl = it.payload
        exists = db.scalar(select(BusinessOwner.id).where(BusinessOwner.organisation_id == ctx.organisation_id, func.lower(BusinessOwner.name) == pl["name"].lower()))
        if not exists:
            db.add(BusinessOwner(organisation_id=ctx.organisation_id, name=pl["name"][:255], email=pl.get("email"), role=pl.get("role")))
    audit(db, ctx, f"business_context.item_{body.action}", "extracted_item", it.id, {"note": body.note})
    db.commit()
    return row(it)


# ---- process <-> asset mapping -------------------------------------------------------------------------------------------
def _map_view(db, ctx, r: AssetRelationship) -> dict:
    p = db.get(BusinessProcess, r.source_node_id)
    a = db.get(Asset, r.target_node_id)
    return {**row(r), "process": {"id": str(p.id), "name": p.name, "criticality": p.criticality} if p and p.organisation_id == ctx.organisation_id else None,
            "asset": {"id": str(a.id), "name": a.name, "asset_type": a.asset_type, "version": a.version} if a and a.organisation_id == ctx.organisation_id else None}


@router.get("/mappings")
def list_mappings(review_status: str | None = None, process_id: uuid.UUID | None = None, asset_id: uuid.UUID | None = None,
                  page_no: int = Query(1, alias="page"), page_size: int = 100, ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    st = select(AssetRelationship).where(AssetRelationship.organisation_id == ctx.organisation_id, AssetRelationship.source_node_type == "business_process",
                                         AssetRelationship.target_node_type == "asset").order_by(AssetRelationship.created_at.desc())
    if review_status:
        st = st.where(AssetRelationship.review_status == review_status)
    if process_id:
        st = st.where(AssetRelationship.source_node_id == process_id)
    if asset_id:
        st = st.where(AssetRelationship.target_node_id == asset_id)
    return paginate(db, st, page_no, page_size, lambda r: _map_view(db, ctx, r[0]))


class MapIn(BaseModel):
    process_id: uuid.UUID
    asset_id: uuid.UUID
    note: str | None = None


@router.post("/mappings", status_code=201)
def create_mapping(body: MapIn, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    """Human-asserted mapping (provenance=manual, immediately confirmed)."""
    get_owned(db, BusinessProcess, body.process_id, ctx, "Process")
    get_owned(db, Asset, body.asset_id, ctx, "Asset")
    ex = db.scalar(select(AssetRelationship).where(AssetRelationship.organisation_id == ctx.organisation_id, AssetRelationship.source_node_id == body.process_id,
                                                   AssetRelationship.target_node_id == body.asset_id, AssetRelationship.rel_type == "DEPENDS_ON"))
    if ex:
        raise HTTPException(409, "Mapping already exists")
    r = AssetRelationship(organisation_id=ctx.organisation_id, source_node_type="business_process", source_node_id=body.process_id,
                          target_node_type="asset", target_node_id=body.asset_id, rel_type="DEPENDS_ON", provenance="manual",
                          review_status="confirmed", attributes={"note": body.note, "created_by": str(ctx.user.id)})
    db.add(r)
    db.flush()
    audit(db, ctx, "business_context.mapping_create", "mapping", r.id)
    db.commit()
    return _map_view(db, ctx, r)


@router.post("/mappings/propose", status_code=202)
def propose(ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    st = ai_status(db, ctx.organisation_id)
    if not st["available"]:
        raise HTTPException(409, {"message": "AI-assisted mapping is unavailable; create mappings manually.", "blocked_reasons": st["blocked_reasons"]})
    job = create_job(db, ctx.organisation_id, "business_context.map_processes", {}, created_by=ctx.user.id)
    enqueue(job)
    return {"job_id": str(job.id)}


class MapReview(BaseModel):
    action: str = Field(pattern="^(confirm|reject|modify)$")
    note: str | None = None
    new_asset_id: uuid.UUID | None = None
    new_process_id: uuid.UUID | None = None


@router.post("/mappings/{mid}/review")
def review_mapping(mid: uuid.UUID, body: MapReview, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    r = get_owned(db, AssetRelationship, mid, ctx, "Mapping")
    if r.source_node_type != "business_process":
        raise HTTPException(404, "Mapping not found")
    try:
        mapping.review_mapping(db, ctx.organisation_id, r, body.action, user_id=ctx.user.id, note=body.note,
                               new_asset_id=body.new_asset_id, new_process_id=body.new_process_id)
    except ValueError as e:
        raise HTTPException(422, str(e))
    audit(db, ctx, f"business_context.mapping_{body.action}", "mapping", r.id, {"note": body.note})
    db.commit()
    return _map_view(db, ctx, r)


# ---- missing information ---------------------------------------------------------------------------------------------------
@router.get("/missing-information")
def missing(status: str = "open", min_impact: float = 0, page_no: int = Query(1, alias="page"), page_size: int = 50,
            ctx: OrgContext = Depends(require_org()), db: Session = Depends(get_db)):
    st = select(MissingInformationItem).where(MissingInformationItem.organisation_id == ctx.organisation_id, MissingInformationItem.status == status,
                                              MissingInformationItem.impact_score >= min_impact).order_by(MissingInformationItem.impact_score.desc(), MissingInformationItem.id)
    return paginate(db, st, page_no, page_size, lambda r: row(r[0]))


@router.post("/missing-information/refresh", status_code=202)
def refresh_missing(ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    job = create_job(db, ctx.organisation_id, "business_context.refresh_missing_information", {}, created_by=ctx.user.id)
    enqueue(job)
    return {"job_id": str(job.id)}


class MissingUpdate(BaseModel):
    status: str = Field(pattern="^(open|answered|dismissed)$")
    answer: str | None = None
    apply: dict | None = Field(default=None, description="Optional structured fields to apply to a business_process target "
                                                          "(criticality, data_sensitivity, recovery_requirements, is_critical)")


@router.patch("/missing-information/{mid}")
def update_missing(mid: uuid.UUID, body: MissingUpdate, ctx: OrgContext = Depends(require_org("analyst")), db: Session = Depends(get_db)):
    m = get_owned(db, MissingInformationItem, mid, ctx, "Item")
    if body.status == "answered" and not (body.answer and body.answer.strip()) and not body.apply:
        raise HTTPException(422, "An answer is required")
    if body.apply:
        if m.target_type != "business_process":
            raise HTTPException(422, "Structured apply is only supported for business_process targets; update assets via the assets API")
        p = get_owned(db, BusinessProcess, m.target_id, ctx, "Process")
        allowed = {"criticality", "data_sensitivity", "recovery_requirements", "is_critical"}
        bad = set(body.apply) - allowed
        if bad:
            raise HTTPException(422, f"Cannot apply fields {sorted(bad)}")
        for k, v in body.apply.items():
            setattr(p, k, v)
        p.provenance, p.review_status = "manual", "confirmed"
    m.status, m.answer = body.status, body.answer
    audit(db, ctx, "business_context.missing_info_update", "missing_information", m.id, {"status": body.status})
    db.commit()
    return row(m)
