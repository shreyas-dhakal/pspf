import uuid

from fastapi import APIRouter

from app.collectors.api_support import Database, Page, PageSize, Viewer
from app.engines.normalisation.store import pagination, require_owned, row_dict, scoped
from app.models import Application, Asset

router = APIRouter()


def detail(db, org, row):
    asset = require_owned(db, Asset, org, row.asset_id)
    return {**row_dict(row), "name": asset.name, "version": asset.version, "asset": row_dict(asset)}


@router.get("")
def applications(ctx: Viewer, db: Database, page: Page = 1, page_size: PageSize = 50,
                 scope_id: uuid.UUID | None = None):
    query = scoped(Application, ctx.organisation_id).join(Asset, Asset.id == Application.asset_id).where(
        Asset.organisation_id == ctx.organisation_id)
    if scope_id:
        query = query.where(Asset.scope_id == scope_id)
    return pagination(db, query.order_by(Asset.name, Application.id), page, page_size,
                      lambda row: detail(db, ctx.organisation_id, row))


@router.get("/{application_id}")
def application(application_id: uuid.UUID, ctx: Viewer, db: Database):
    return detail(db, ctx.organisation_id, require_owned(db, Application, ctx.organisation_id, application_id))
