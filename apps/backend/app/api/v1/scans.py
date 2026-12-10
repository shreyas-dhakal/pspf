import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.collectors.api_support import Analyst, Database, Idempotency, Page, PageSize, Viewer, discovery_job
from app.engines.normalisation.snapshots import changes, snapshot_coverage
from app.engines.normalisation.store import pagination, require_owned, row_dict, scoped
from app.models import Asset, ScanSnapshot

router = APIRouter()


class ScanRequest(BaseModel):
    kind: Literal["vulnerabilities", "lifecycle", "legacy"]
    asset_id: uuid.UUID | None = None
    scope_id: uuid.UUID | None = None


@router.post("", status_code=202)
def start_scan(payload: ScanRequest, ctx: Analyst, db: Database, key: Idempotency = None):
    if payload.asset_id:
        asset = require_owned(db, Asset, ctx.organisation_id, payload.asset_id)
        if payload.scope_id and asset.scope_id != payload.scope_id:
            raise HTTPException(422, "Asset and scope do not match")
    return discovery_job(db, ctx, f"discovery.{payload.kind}", key=key, scope_id=payload.scope_id,
                         params=payload.model_dump(mode="json", exclude={"kind"}))[0]


@router.get("")
def list_scans(ctx: Viewer, db: Database, page: Page = 1, page_size: PageSize = 50,
               scope_id: uuid.UUID | None = None):
    query = scoped(ScanSnapshot, ctx.organisation_id)
    if scope_id:
        query = query.where(ScanSnapshot.scope_id == scope_id)
    return pagination(db, query.order_by(ScanSnapshot.taken_at.desc(), ScanSnapshot.id), page, page_size,
                      lambda row: {**{key: value for key, value in row_dict(row).items() if key != "diff_from_previous"},
                                   **snapshot_coverage(row)})


@router.get("/{snapshot_id}")
def scan(snapshot_id: uuid.UUID, ctx: Viewer, db: Database):
    snapshot = require_owned(db, ScanSnapshot, ctx.organisation_id, snapshot_id)
    return {**row_dict(snapshot), **snapshot_coverage(snapshot)}


@router.get("/{snapshot_id}/diff")
def scan_diff(snapshot_id: uuid.UUID, ctx: Viewer, db: Database, previous_id: uuid.UUID | None = None):
    org = ctx.organisation_id
    current = require_owned(db, ScanSnapshot, org, snapshot_id)
    now = current.diff_from_previous or {}
    coverage = snapshot_coverage(current)
    if previous_id is None:
        return {**coverage, **{key: now.get(key) for key in ("inventory_changes", "previous_snapshot_id",
                                                           "finding_methods")},
                "finding_comparison_available": now.get("finding_comparison_available", False)
                and coverage["vulnerability_coverage"] == "assessed",
                "finding_changes": now.get("finding_changes") if coverage["vulnerability_coverage"] == "assessed" else None}
    previous = require_owned(db, ScanSnapshot, org, previous_id)
    then = previous.diff_from_previous or {}
    if current.scope_id != previous.scope_id or now.get("source_key") != then.get("source_key"):
        raise HTTPException(422, "Snapshots must refer to the same scope and source")
    comparable = (then.get("vulnerability_coverage") == now.get("vulnerability_coverage") == "assessed"
                  and then.get("finding_methods") == now.get("finding_methods"))
    return {**coverage, "previous_snapshot_id": previous_id, "finding_comparison_available": comparable,
            "finding_methods": now.get("finding_methods"),
            "inventory_changes": changes(then.get("inventory", {}), now.get("inventory", {})),
            "finding_changes": changes(then["findings"], now["findings"]) if comparable else None}
