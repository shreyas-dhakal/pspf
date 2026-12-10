import uuid

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import func, or_, select

from app.collectors.api_support import Analyst, Database, Page, PageSize, Viewer
from app.engines.normalisation.identity import ASSET_TYPES, Observation
from app.engines.normalisation.store import (evidence_ids, lock_org, pagination, require_owned, row_dict, scoped,
                                             upsert_asset)
from app.models import AssessmentScope, Asset, Host, LifecycleRecord, ScanSnapshot, SoftwareComponent, VulnerabilityFinding

router = APIRouter()


class ManualAsset(Observation):
    scope_id: uuid.UUID | None = Field(default=None)


@router.get("")
def list_assets(ctx: Viewer, db: Database, page: Page = 1, page_size: PageSize = 50, asset_type: str | None = None,
                q: str | None = None, deployment_state: str | None = None, scope_id: uuid.UUID | None = None):
    query = scoped(Asset, ctx.organisation_id).order_by(Asset.name, Asset.id)
    for field, value in ((Asset.asset_type, asset_type), (Asset.deployment_state, deployment_state), (Asset.scope_id, scope_id)):
        if value is not None:
            query = query.where(field == value)
    if q:
        query = query.where(Asset.name.icontains(q, autoescape=True))
    return pagination(db, query, page, page_size)


@router.get("/coverage")
def coverage(ctx: Viewer, db: Database, scope_id: uuid.UUID | None = None):
    query = select(Asset.asset_type, Asset.deployment_state, func.count(Asset.id)).where(
        Asset.organisation_id == ctx.organisation_id)
    if scope_id:
        query = query.where(Asset.scope_id == scope_id)
    counts = {}
    for category, state, count in db.execute(query.group_by(Asset.asset_type, Asset.deployment_state)):
        counts.setdefault(category, {}).update({state: count})
    supported = {"application", "operating_system", "runtime", "framework", "library", "container", "server", "hardware"}
    return {
        "categories": [{"asset_type": category, "counts": counts.get(category, {}),
                        "state": "assessed" if category in counts else "unassessed" if category in supported else "unsupported",
                        "automated_collection_supported": category in supported}
                       for category in sorted(ASSET_TYPES - {"unknown"})],
        "unknown_assets": sum(counts.get("unknown", {}).values()),
        "unverified_observations": sum(count for states in counts.values() for state, count in states.items()
                                       if state != "observed_deployed"),
    }


@router.get("/hosts")
def hosts(ctx: Viewer, db: Database, page: Page = 1, page_size: PageSize = 50, scope_id: uuid.UUID | None = None):
    org = ctx.organisation_id
    query = scoped(Asset, org).where(Asset.asset_type.in_(["server", "virtual_machine"]))
    if scope_id:
        query = query.where(Asset.scope_id == scope_id)

    def host_details(asset):
        host = db.scalar(scoped(Host, org).where(Host.asset_id == asset.id))
        return {**row_dict(asset), "host": row_dict(host) if host else None}

    return pagination(db, query.order_by(Asset.name, Asset.id), page, page_size, host_details)


@router.post("", status_code=201)
def create_asset(payload: ManualAsset, ctx: Analyst, db: Database):
    from fastapi import HTTPException

    org = ctx.organisation_id
    scope = payload.scope_id
    if scope:
        require_owned(db, AssessmentScope, org, scope)
    parent = require_owned(db, Asset, org, payload.parent_asset_id) if payload.parent_asset_id else None
    if parent and parent.scope_id != scope:
        raise HTTPException(422, "Parent asset must belong to the same scope")
    lock_org(db, org)
    try:
        item = Observation.model_validate(payload.model_dump(exclude={"scope_id"}))
        asset = upsert_asset(db, org, item, scope_id=scope, parent=parent,
                             source_identifier=f"manual:{ctx.user.id}", collector="manual", source_type="manual")
    except ValueError as error:
        db.rollback()
        raise HTTPException(422, str(error)) from error
    db.commit()
    return row_dict(asset)


@router.get("/{asset_id}")
def detail(asset_id: uuid.UUID, ctx: Viewer, db: Database):
    org = ctx.organisation_id
    asset = require_owned(db, Asset, org, asset_id)
    return {**row_dict(asset), "evidence_ids": evidence_ids(db, org, "asset", asset_id)}


@router.get("/{asset_id}/components")
def asset_components(asset_id: uuid.UUID, ctx: Viewer, db: Database, page: Page = 1, page_size: PageSize = 50):
    require_owned(db, Asset, ctx.organisation_id, asset_id)
    query = scoped(SoftwareComponent, ctx.organisation_id).where(or_(
        SoftwareComponent.asset_id == asset_id, SoftwareComponent.host_or_app_asset_id == asset_id))
    return pagination(db, query.order_by(SoftwareComponent.name, SoftwareComponent.id), page, page_size)


@router.get("/{asset_id}/lifecycle")
def asset_lifecycle(asset_id: uuid.UUID, ctx: Viewer, db: Database, page: Page = 1, page_size: PageSize = 50):
    from app.api.v1.lifecycle import lifecycle_detail

    org = ctx.organisation_id
    asset = require_owned(db, Asset, org, asset_id)
    query = scoped(LifecycleRecord, org).where(LifecycleRecord.asset_id == asset_id)
    return pagination(db, query.order_by(LifecycleRecord.created_at.desc(), LifecycleRecord.id), page, page_size,
                      lambda row: lifecycle_detail(db, org, row, asset))


@router.get("/{asset_id}/vulnerabilities")
def asset_vulnerabilities(asset_id: uuid.UUID, ctx: Viewer, db: Database, page: Page = 1, page_size: PageSize = 50):
    from app.api.v1.vulnerabilities import finding_detail, finding_query

    org = ctx.organisation_id
    require_owned(db, Asset, org, asset_id)
    children = select(Asset.id).where(Asset.organisation_id == org, Asset.parent_asset_id == asset_id)
    query = finding_query(org).where(or_(VulnerabilityFinding.asset_id == asset_id, VulnerabilityFinding.asset_id.in_(children)))
    return pagination(db, query, page, page_size, lambda row: finding_detail(db, org, row))


@router.get("/{asset_id}/history")
def asset_history(asset_id: uuid.UUID, ctx: Viewer, db: Database, page: Page = 1, page_size: PageSize = 50):
    from sqlalchemy import cast
    from sqlalchemy.dialects.postgresql import JSONB

    org = ctx.organisation_id
    require_owned(db, Asset, org, asset_id)
    key = str(asset_id)
    query = scoped(ScanSnapshot, org).where(cast(ScanSnapshot.diff_from_previous["inventory"], JSONB).has_key(key))
    return pagination(db, query.order_by(ScanSnapshot.taken_at.desc(), ScanSnapshot.id), page, page_size,
                      lambda row: {"snapshot_id": row.id, "taken_at": row.taken_at,
                                   "asset": row.diff_from_previous["inventory"][key]})
