import uuid

from fastapi import APIRouter, HTTPException

from app.collectors.api_support import Database, Page, PageSize, Viewer
from app.engines.normalisation.snapshots import changes
from app.engines.normalisation.store import pagination, require_owned, row_dict, scoped
from app.models import ScanSnapshot

router = APIRouter()


@router.get("")
def list_scans(ctx: Viewer, db: Database, page: Page = 1, page_size: PageSize = 50,
               scope_id: uuid.UUID | None = None):
    query = scoped(ScanSnapshot, ctx.organisation_id)
    if scope_id:
        query = query.where(ScanSnapshot.scope_id == scope_id)
    return pagination(db, query.order_by(ScanSnapshot.taken_at.desc(), ScanSnapshot.id), page, page_size,
                      lambda row: {key: value for key, value in row_dict(row).items() if key != "diff_from_previous"})


@router.get("/{snapshot_id}")
def scan(snapshot_id: uuid.UUID, ctx: Viewer, db: Database):
    return row_dict(require_owned(db, ScanSnapshot, ctx.organisation_id, snapshot_id))


@router.get("/{snapshot_id}/diff")
def scan_diff(snapshot_id: uuid.UUID, ctx: Viewer, db: Database, previous_id: uuid.UUID | None = None):
    org = ctx.organisation_id
    current = require_owned(db, ScanSnapshot, org, snapshot_id)
    now = current.diff_from_previous or {}
    if previous_id is None:
        return {key: now.get(key) for key in ("inventory_changes", "finding_changes", "previous_snapshot_id")}
    previous = require_owned(db, ScanSnapshot, org, previous_id)
    then = previous.diff_from_previous or {}
    if current.scope_id != previous.scope_id or now.get("source_key") != then.get("source_key"):
        raise HTTPException(422, "Snapshots must refer to the same scope and source")
    return {"previous_snapshot_id": previous_id,
            "inventory_changes": changes(then.get("inventory", {}), now.get("inventory", {})),
            "finding_changes": changes(then["findings"], now["findings"])
            if then.get("findings") is not None and now.get("findings") is not None else None}
