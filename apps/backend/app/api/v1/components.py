import uuid

from fastapi import APIRouter

from app.collectors.api_support import Database, Page, PageSize, Viewer
from app.engines.normalisation.store import evidence_ids, pagination, require_owned, row_dict, scoped
from app.models import SoftwareComponent

router = APIRouter()


@router.get("")
def list_components(ctx: Viewer, db: Database, page: Page = 1, page_size: PageSize = 50,
                    ecosystem: str | None = None, asset_id: uuid.UUID | None = None, declared_only: bool | None = None):
    query = scoped(SoftwareComponent, ctx.organisation_id)
    for field, value in ((SoftwareComponent.ecosystem, ecosystem), (SoftwareComponent.host_or_app_asset_id, asset_id),
                         (SoftwareComponent.declared_only, declared_only)):
        if value is not None:
            query = query.where(field == value)
    return pagination(db, query.order_by(SoftwareComponent.name, SoftwareComponent.id), page, page_size)


@router.get("/{component_id}")
def component(component_id: uuid.UUID, ctx: Viewer, db: Database):
    org = ctx.organisation_id
    row = require_owned(db, SoftwareComponent, org, component_id)
    return {**row_dict(row), "evidence_ids": evidence_ids(db, org, "asset", row.asset_id)}
