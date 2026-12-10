import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.collectors.api_support import Admin, Analyst, Database, Idempotency, Page, PageSize, Viewer, discovery_job
from app.core.evidence import record_evidence
from app.engines.normalisation.store import evidence_ids, pagination, require_owned, row_dict, scoped
from app.models import Asset, ScanSnapshot, SourceFreshness, VulnerabilityFinding, VulnerabilityRecord

router = APIRouter()


class FindingStatus(BaseModel):
    status: Literal["open", "under_review", "mitigated", "resolved", "not_affected", "risk_accepted", "unknown"]
    justification: str = Field(min_length=3, max_length=5000, pattern=r"\S")


class SyncBody(BaseModel):
    asset_id: uuid.UUID | None = None
    scope_id: uuid.UUID | None = None


def finding_query(org):
    return scoped(VulnerabilityFinding, org).order_by(VulnerabilityFinding.created_at.desc(), VulnerabilityFinding.id)


def finding_detail(db, org, row):
    advisory = db.get(VulnerabilityRecord, row.vulnerability_id)
    asset = require_owned(db, Asset, org, row.asset_id)
    return {**row_dict(row), "asset_name": asset.name, "component_purl": asset.purl,
            "vulnerability": row_dict(advisory), "primary_id": advisory.primary_id, "severity": advisory.severity,
            "cvss_score": advisory.cvss_score, "kev_listed": advisory.kev_listed, "epss_score": advisory.epss_score,
            "evidence_ids": evidence_ids(db, org, "vulnerability_finding", row.id)}


@router.get("")
def findings(ctx: Viewer, db: Database, page: Page = 1, page_size: PageSize = 50, status: str | None = None,
             severity: str | None = None, asset_id: uuid.UUID | None = None, scope_id: uuid.UUID | None = None,
             snapshot_id: uuid.UUID | None = None, kev_listed: bool | None = None):
    org = ctx.organisation_id
    query = finding_query(org).join(VulnerabilityRecord, VulnerabilityRecord.id == VulnerabilityFinding.vulnerability_id)
    if scope_id:
        query = query.join(Asset, Asset.id == VulnerabilityFinding.asset_id).where(
            Asset.organisation_id == org, Asset.scope_id == scope_id)
    for field, value in ((VulnerabilityFinding.status, status), (VulnerabilityRecord.severity, severity),
                         (VulnerabilityFinding.asset_id, asset_id), (VulnerabilityFinding.scan_snapshot_id, snapshot_id),
                         (VulnerabilityRecord.kev_listed, kev_listed)):
        if value is not None:
            query = query.where(field == value)
    return pagination(db, query, page, page_size, lambda row: finding_detail(db, org, row))


@router.get("/freshness")
def source_freshness(ctx: Viewer, db: Database):
    keys = ["osv", "kev", "epss", "nvd", "grype_db", "endoflife"]
    data = {row.source: row_dict(row) for row in db.scalars(select(SourceFreshness).where(SourceFreshness.source.in_(keys)))}
    return {"items": [data.get(key, {"source": key, "status": "never"}) for key in keys]}


@router.get("/snapshots/{snapshot_id}/diff")
def finding_diff(snapshot_id: uuid.UUID, ctx: Viewer, db: Database):
    snapshot = require_owned(db, ScanSnapshot, ctx.organisation_id, snapshot_id)
    diff = snapshot.diff_from_previous or {}
    return {"snapshot_id": snapshot_id, "previous_snapshot_id": diff.get("previous_snapshot_id"),
            "finding_changes": diff.get("finding_changes")}


@router.get("/{finding_id}")
def finding(finding_id: uuid.UUID, ctx: Viewer, db: Database):
    org = ctx.organisation_id
    return finding_detail(db, org, require_owned(db, VulnerabilityFinding, org, finding_id))


@router.patch("/{finding_id}/status")
def set_status(finding_id: uuid.UUID, payload: FindingStatus, ctx: Analyst, db: Database):
    org = ctx.organisation_id
    row = require_owned(db, VulnerabilityFinding, org, finding_id)
    asset = require_owned(db, Asset, org, row.asset_id)
    record_evidence(db, organisation_id=org, source_type="manual", source_identifier=f"finding-status:{finding_id}",
                    collector="finding_review", kind="assertion", scope_id=asset.scope_id,
                    text_excerpt=payload.justification, content={"previous_status": row.status, "status": payload.status,
                                                                "reviewer_id": str(ctx.user.id)},
                    link_to=[("vulnerability_finding", finding_id, "review")])
    row.status, row.status_justification = payload.status, payload.justification
    db.commit()
    return finding_detail(db, org, row)


@router.post("/sync", status_code=202)
def sync(ctx: Analyst, db: Database, payload: SyncBody | None = None, key: Idempotency = None):
    payload = payload or SyncBody()
    if payload.asset_id:
        asset = require_owned(db, Asset, ctx.organisation_id, payload.asset_id)
        if payload.scope_id and asset.scope_id != payload.scope_id:
            raise HTTPException(422, "Asset and scope do not match")
    return discovery_job(db, ctx, "discovery.vulnerabilities", params=payload.model_dump(mode="json"), key=key,
                         scope_id=payload.scope_id)[0]


@router.post("/sync-feeds", status_code=202)
def sync_feeds(ctx: Admin, db: Database, key: Idempotency = None):
    return discovery_job(db, ctx, "discovery.feeds", key=key)[0]
