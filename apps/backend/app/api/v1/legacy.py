import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.collectors.api_support import Analyst, Database, Idempotency, Page, PageSize, Viewer, discovery_job
from app.core.evidence import record_evidence
from app.engines.legacy_classification.rules import definition
from app.engines.normalisation.store import evidence_ids, pagination, require_owned, row_dict, scoped
from app.models import Asset, Evidence, ExtractedContextItem, LegacyClassification

router = APIRouter()


class RecomputeBody(BaseModel):
    asset_id: uuid.UUID | None = None
    scope_id: uuid.UUID | None = None


class CriterionBody(BaseModel):
    asset_id: uuid.UUID
    criterion: str = Field(max_length=80)
    value: Literal["true", "false", "unknown"]
    explanation: str = Field(min_length=1, max_length=5000)
    evidence_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)


@router.get("")
def classifications(ctx: Viewer, db: Database, page: Page = 1, page_size: PageSize = 50, state: str | None = None,
                    asset_id: uuid.UUID | None = None, history: bool = False):
    org = ctx.organisation_id
    query = scoped(LegacyClassification, org)
    if not history:
        query = query.where(LegacyClassification.is_current)
    if state:
        query = query.where(LegacyClassification.state == state)
    if asset_id:
        query = query.where(LegacyClassification.asset_id == asset_id)
    return pagination(db, query.order_by(LegacyClassification.created_at.desc(), LegacyClassification.id), page, page_size,
                      lambda row: {**row_dict(row), "definition_version": definition()["criteria_version"],
                                   "evidence_ids": evidence_ids(db, org, "legacy_classification", row.id)})


@router.get("/summary")
def summary(ctx: Viewer, db: Database, scope_id: uuid.UUID | None = None):
    command = select(LegacyClassification.state, func.count()).join(Asset, Asset.id == LegacyClassification.asset_id).where(
        LegacyClassification.organisation_id == ctx.organisation_id, Asset.organisation_id == ctx.organisation_id,
        LegacyClassification.is_current)
    assets = select(func.count(Asset.id)).where(Asset.organisation_id == ctx.organisation_id)
    if scope_id:
        command = command.where(Asset.scope_id == scope_id)
        assets = assets.where(Asset.scope_id == scope_id)
    counts = dict(db.execute(command.group_by(LegacyClassification.state)).all())
    return {"counts": counts, "unassessed": db.scalar(assets) - sum(counts.values()),
            "definition_version": definition()["criteria_version"]}


@router.get("/definition")
def get_definition(ctx: Viewer):
    return definition()


@router.post("/criteria", status_code=201)
def add_criterion(payload: CriterionBody, ctx: Analyst, db: Database):
    org = ctx.organisation_id
    asset = require_owned(db, Asset, org, payload.asset_id)
    if payload.criterion not in definition()["categories"]["B"]:
        raise HTTPException(422, "Unknown organisational impact criterion")
    links = set()
    for ref in payload.evidence_ids:
        evidence = require_owned(db, Evidence, org, ref)
        if evidence.verification_status == "rejected":
            raise HTTPException(422, "Rejected evidence cannot support a criterion")
        links.add(str(ref))
    evidence = record_evidence(db, organisation_id=org, source_type="manual", collector="legacy_classification",
                               source_identifier=f"legacy:{asset.id}:{payload.criterion}", kind="assertion",
                               scope_id=asset.scope_id, text_excerpt=payload.explanation, reference_ids=sorted(links),
                               content={"asset_id": str(asset.id), "criterion": payload.criterion, "value": payload.value},
                               link_to=[("asset", asset.id, "context")])
    links.add(str(evidence.id))
    item = ExtractedContextItem(organisation_id=org, item_type=payload.criterion[:48], review_status="confirmed",
                                payload=payload.model_dump(mode="json", exclude={"evidence_ids"}), evidence_ids=sorted(links))
    db.add(item)
    db.commit()
    return row_dict(item)


@router.post("/recompute", status_code=202)
def recompute(ctx: Analyst, db: Database, payload: RecomputeBody | None = None, key: Idempotency = None):
    payload = payload or RecomputeBody()
    if payload.asset_id:
        asset = require_owned(db, Asset, ctx.organisation_id, payload.asset_id)
        if payload.scope_id and asset.scope_id != payload.scope_id:
            raise HTTPException(422, "Asset and scope do not match")
    return discovery_job(db, ctx, "discovery.legacy", params=payload.model_dump(mode="json"), key=key,
                         scope_id=payload.scope_id)[0]
