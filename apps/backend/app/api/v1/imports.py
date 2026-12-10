import hashlib
import os
import uuid
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.collectors.api_support import Analyst, Database, Idempotency, Page, PageSize, Viewer, request_digest
from app.collectors.security import git_target, image_target
from app.core.config import get_settings
from app.engines.normalisation.identity import Observation
from app.engines.normalisation.jobs import storage_dir
from app.engines.normalisation.store import dispatch_job, lock_org, owned, pagination, require_owned, scoped
from app.jobs.celery_app import create_job
from app.models import AssessmentScope, Asset, DataSource, Job

router = APIRouter()

ImportKind = Literal["csv", "json", "repo_zip", "cyclonedx", "spdx", "osquery", "infra"]


class RemoteImport(BaseModel):
    authorised: Literal[True]
    scope_id: uuid.UUID | None = None
    asset_id: uuid.UUID | None = None
    source_key: str | None = Field(default=None, min_length=1, max_length=255)


class GitImport(RemoteImport):
    url: str = Field(min_length=8, max_length=1024)


class DockerImport(RemoteImport):
    image: str = Field(min_length=8, max_length=512)


def register_import(db, ctx, kind, name, digest, config, key, scope_id, storage_key=None):
    org = ctx.organisation_id
    if scope_id:
        require_owned(db, AssessmentScope, org, scope_id)
    if config.get("asset_id"):
        asset = require_owned(db, Asset, org, uuid.UUID(config["asset_id"]))
        if asset.scope_id != scope_id:
            raise HTTPException(422, "Import scope must match the target asset scope")
    idempotency = request_digest([kind, scope_id, key or digest, config.get("source_key") if not key else None])
    lock_org(db, org)
    existing = db.scalar(scoped(Job, org).where(
        Job.idempotency_key == idempotency, Job.kind == "discovery.import", Job.status.in_(["queued", "running", "succeeded"])))
    if existing:
        previous = owned(db, DataSource, org, uuid.UUID(existing.params["source_id"]))
        if not previous or previous.content_hash != digest or previous.config != config:
            raise HTTPException(409, "Idempotency key was used for a different import")
        if storage_key:
            (storage_dir(org) / storage_key).unlink(missing_ok=True)
        db.commit()
        dispatch_job(org, existing.id)
        return {"job_id": str(existing.id)}
    source = DataSource(organisation_id=org, scope_id=scope_id, kind=kind, name=name,
                        content_hash=digest, config=config, storage_key=storage_key)
    db.add(source)
    db.flush()
    job = create_job(db, org, "discovery.import", params={"source_id": str(source.id)},
                     idempotency_key=idempotency, created_by=ctx.user.id, scope_id=scope_id)
    dispatch_job(org, job.id)
    return {"job_id": str(job.id)}


@router.post("", status_code=202)
def upload(ctx: Analyst, db: Database, kind: Annotated[ImportKind, Form()],
           file: Annotated[UploadFile, File()], scope_id: Annotated[uuid.UUID | None, Form()] = None,
           asset_id: Annotated[uuid.UUID | None, Form()] = None,
           source_key: Annotated[str | None, Form(min_length=1, max_length=255)] = None, key: Idempotency = None):
    name = Path((file.filename or kind).replace("\\", "/")).name[:255]
    suffix = ".csv" if name.lower().endswith(".csv") else ""
    directory = storage_dir(ctx.organisation_id)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = directory / f"{uuid.uuid4().hex}{suffix}"
    limit = get_settings().max_upload_mb * 1024**2
    digest = hashlib.sha256()
    total = 0
    try:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as output:
            while piece := file.file.read(1024 * 1024):
                total += len(piece)
                if total > limit:
                    raise HTTPException(413, "Upload exceeds configured file size")
                digest.update(piece)
                output.write(piece)
        if not total:
            raise HTTPException(422, "Inventory file is empty")
        checksum = digest.hexdigest()
        config = {"source_key": source_key or request_digest([checksum, asset_id]), "asset_id": str(asset_id) if asset_id else None}
        return register_import(db, ctx, kind, name, checksum, config, key, scope_id, path.name)
    except HTTPException:
        path.unlink(missing_ok=True)
        raise


@router.get("")
def import_jobs(ctx: Viewer, db: Database, page: Page = 1, page_size: PageSize = 50):
    query = scoped(Job, ctx.organisation_id).where(Job.kind == "discovery.import").order_by(Job.created_at.desc(), Job.id)
    return pagination(db, query, page, page_size,
                      lambda job: {"job_id": str(job.id), "status": job.status, "scope_id": job.scope_id,
                                   "created_at": job.created_at, "result": job.result, "error": job.error})


@router.post("/git", status_code=202)
def git_import(payload: GitImport, ctx: Analyst, db: Database, key: Idempotency = None):
    try:
        git_target(payload.url)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    display = payload.url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".git")[:255]
    config = {"url": payload.url, "source_key": payload.source_key or payload.url,
              "asset_id": str(payload.asset_id) if payload.asset_id else None}
    return register_import(db, ctx, "git", display, request_digest(config), config,
                           key or uuid.uuid4().hex, payload.scope_id)


@router.post("/docker-image", status_code=202)
def docker_image(payload: DockerImport, ctx: Analyst, db: Database, key: Idempotency = None):
    try:
        image = image_target(payload.image)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    config = {"image": image, "source_key": payload.source_key or image,
              "asset_id": str(payload.asset_id) if payload.asset_id else None}
    return register_import(db, ctx, "docker_image", image[:255], request_digest(config), config,
                           key or uuid.uuid4().hex, payload.scope_id)


@router.get("/templates")
def templates(ctx: Viewer):
    return {"items": ["inventory.csv", "inventory.schema.json", "infra.csv", "infra.schema.json"]}


@router.get("/templates/{name}")
def template(name: str, ctx: Viewer):
    filename = {"Content-Disposition": f'attachment; filename="{name}"'}
    if name in {"inventory.csv", "infra.csv"}:
        return Response(",".join(Observation.model_fields) + "\n", media_type="text/csv", headers=filename)
    if name in {"inventory.schema.json", "infra.schema.json"}:
        import json
        schema = {"$schema": "https://json-schema.org/draft/2020-12/schema",
                  "type": "object", "required": ["assets"],
                  "properties": {"assets": {"type": "array", "items": Observation.model_json_schema()}}}
        return Response(json.dumps(schema, indent=2), media_type="application/schema+json", headers=filename)
    raise HTTPException(404, "Unknown import template")
