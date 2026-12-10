import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import or_, select

from app.collectors.api_support import Admin, Analyst, Database, Idempotency, Page, PageSize, Viewer, discovery_job
from app.core.evidence import record_evidence
from app.engines.normalisation.store import evidence_ids, pagination, require_owned, row_dict, scoped
from app.models import Asset, Evidence, LifecycleRecord, VendorSupportRecord

router = APIRouter()


class SupportBody(BaseModel):
    asset_id: uuid.UUID | None = None
    product_id: uuid.UUID | None = None
    provider: str = Field(min_length=1, max_length=255)
    entitlement: Literal["standard", "extended", "custom", "none_verified"]
    start_date: date | None = None
    end_date: date | None = None
    evidence_id: uuid.UUID | None = None
    documentation: str | None = Field(default=None, min_length=1, max_length=20000)

    @model_validator(mode="after")
    def validate_period_and_target(self):
        if (self.asset_id is None) == (self.product_id is None):
            raise ValueError("Set exactly one of asset_id and product_id")
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("Support start date must precede end date")
        if not self.evidence_id and not self.documentation:
            raise ValueError("Provide support documentation or an existing evidence reference")
        return self


class SyncBody(BaseModel):
    asset_id: uuid.UUID | None = None
    scope_id: uuid.UUID | None = None


def lifecycle_detail(db, org, record, asset):
    today = datetime.now(UTC).date()
    targets = [VendorSupportRecord.asset_id == asset.id]
    if record.product_id:
        targets.append(VendorSupportRecord.product_id == record.product_id)
    entitlements = db.scalars(scoped(VendorSupportRecord, org).where(
        or_(*targets), VendorSupportRecord.evidence_id.is_not(None),
        or_(VendorSupportRecord.start_date.is_(None), VendorSupportRecord.start_date <= today),
        or_(VendorSupportRecord.end_date.is_(None), VendorSupportRecord.end_date >= today),
    ))
    refs = evidence_ids(db, org, "lifecycle_record", record.id)
    source = db.scalar(scoped(Evidence, org).where(Evidence.id.in_([uuid.UUID(ref) for ref in refs])).limit(1)) if refs else None
    installed = (source.content or {}).get("installed_version") if source else asset.version if record.is_current else None
    return {**row_dict(record), "asset_name": asset.name, "installed_version": installed,
            "support_records": [row_dict(row) for row in entitlements] if record.is_current else [],
            "evidence_ids": refs}


def lifecycle_query(org):
    return scoped(LifecycleRecord, org).join(Asset, Asset.id == LifecycleRecord.asset_id).where(
        Asset.organisation_id == org)


@router.get("")
def lifecycles(ctx: Viewer, db: Database, page: Page = 1, page_size: PageSize = 50, state: str | None = None,
               asset_id: uuid.UUID | None = None, scope_id: uuid.UUID | None = None, history: bool = False):
    org = ctx.organisation_id
    query = lifecycle_query(org)
    if not history:
        query = query.where(LifecycleRecord.is_current)
    for field, value in ((LifecycleRecord.asset_id, asset_id), (LifecycleRecord.state, state), (Asset.scope_id, scope_id)):
        if value is not None:
            query = query.where(field == value)
    return pagination(db, query.order_by(LifecycleRecord.created_at.desc(), LifecycleRecord.id), page, page_size,
                      lambda row: lifecycle_detail(db, org, row, require_owned(db, Asset, org, row.asset_id)))


@router.get("/upcoming")
def upcoming(ctx: Viewer, db: Database, page: Page = 1, page_size: PageSize = 50,
             days: Annotated[int, Query(ge=1, le=1095)] = 180, scope_id: uuid.UUID | None = None):
    org = ctx.organisation_id
    today = datetime.now(UTC).date()
    end = today + timedelta(days=days)
    query = lifecycle_query(org).where(LifecycleRecord.is_current, or_(
        LifecycleRecord.standard_support_end.between(today, end), LifecycleRecord.extended_support_end.between(today, end)))
    if scope_id:
        query = query.where(Asset.scope_id == scope_id)
    query = query.order_by(LifecycleRecord.standard_support_end, LifecycleRecord.extended_support_end, LifecycleRecord.id)
    return pagination(db, query, page, page_size,
                      lambda row: lifecycle_detail(db, org, row, require_owned(db, Asset, org, row.asset_id)))


@router.get("/support-records")
def support_records(ctx: Viewer, db: Database, page: Page = 1, page_size: PageSize = 50):
    query = scoped(VendorSupportRecord, ctx.organisation_id).order_by(VendorSupportRecord.created_at.desc(), VendorSupportRecord.id)
    return pagination(db, query, page, page_size)


@router.get("/support-records/{support_id}")
def support_record(support_id: uuid.UUID, ctx: Viewer, db: Database):
    return row_dict(require_owned(db, VendorSupportRecord, ctx.organisation_id, support_id))


def write_support(payload, ctx, db, row=None):
    org = ctx.organisation_id
    target = payload.asset_id or payload.product_id
    if payload.asset_id:
        require_owned(db, Asset, org, target)
    elif not db.scalar(select(Asset.id).where(Asset.organisation_id == org, Asset.product_id == target).limit(1)):
        raise HTTPException(404, "Product is not in this organisation's inventory")
    if payload.evidence_id:
        source = require_owned(db, Evidence, org, payload.evidence_id)
        if source.verification_status == "rejected":
            raise HTTPException(422, "Rejected evidence cannot support an entitlement")
    else:
        source = record_evidence(db, organisation_id=org, source_type="manual",
                                 source_identifier=f"vendor-support:{target}:{payload.provider}"[:512],
                                 collector="vendor_support", text_excerpt=payload.documentation,
                                 kind="assertion", content=payload.model_dump(mode="json", exclude={"documentation"}))
    if not row:
        row = VendorSupportRecord(organisation_id=org)
        db.add(row)
    for key, value in payload.model_dump(exclude={"documentation", "evidence_id"}).items():
        setattr(row, key, value)
    row.evidence_id = source.id
    db.commit()
    return row_dict(row)


@router.post("/support-records", status_code=201)
def create_support(payload: SupportBody, ctx: Analyst, db: Database):
    return write_support(payload, ctx, db)


@router.put("/support-records/{support_id}")
def update_support(support_id: uuid.UUID, payload: SupportBody, ctx: Analyst, db: Database):
    return write_support(payload, ctx, db, require_owned(db, VendorSupportRecord, ctx.organisation_id, support_id))


@router.delete("/support-records/{support_id}", status_code=204)
def delete_support(support_id: uuid.UUID, ctx: Admin, db: Database):
    db.delete(require_owned(db, VendorSupportRecord, ctx.organisation_id, support_id))
    db.commit()


@router.post("/sync", status_code=202)
def sync(ctx: Analyst, db: Database, payload: SyncBody | None = None, key: Idempotency = None):
    payload = payload or SyncBody()
    if payload.asset_id:
        asset = require_owned(db, Asset, ctx.organisation_id, payload.asset_id)
        if payload.scope_id and asset.scope_id != payload.scope_id:
            raise HTTPException(422, "Asset and scope do not match")
    return discovery_job(db, ctx, "discovery.lifecycle", params=payload.model_dump(mode="json"), key=key,
                         scope_id=payload.scope_id)[0]
