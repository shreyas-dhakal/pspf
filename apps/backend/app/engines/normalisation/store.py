import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.inspection import inspect

from app.core.evidence import record_evidence
from app.models import Application, Asset, Evidence, EvidenceLink, Host, Job, Organisation, SoftwareComponent


def scoped(model, org):
    return select(model).where(model.organisation_id == org)


def owned(db, model, org, identifier, *, lock=False):
    query = scoped(model, org).where(model.id == identifier)
    return db.scalar(query.with_for_update() if lock else query)


def require_owned(db, model, org, identifier):
    row = owned(db, model, org, identifier)
    if row is None:
        raise HTTPException(404, "Record not found")
    return row


def lock_org(db, org):
    db.scalar(select(Organisation.id).where(Organisation.id == org).with_for_update())


def dispatch_job(org, identifier):
    from app.core.db import SessionLocal
    from app.jobs.celery_app import enqueue

    with SessionLocal() as db:
        if db.bind.dialect.name == "postgresql":
            db.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": f"discovery-dispatch:{identifier}"})
        job = owned(db, Job, org, identifier)
        if job and job.status == "queued" and not job.celery_task_id:
            enqueue(job)
            return True
    return False


def row_dict(row):
    return {attr.key: getattr(row, attr.key) for attr in inspect(type(row)).column_attrs}


def pagination(db, query, page, page_size, serializer=row_dict):
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    rows = db.scalars(query.offset((page - 1) * page_size).limit(page_size))
    return {"items": [serializer(row) for row in rows], "total": total, "page": page, "page_size": page_size}


def evidence_ids(db, org, target_type, identifier):
    return [str(value) for value in db.scalars(
        select(EvidenceLink.evidence_id).join(Evidence, EvidenceLink.evidence_id == Evidence.id)
        .where(EvidenceLink.organisation_id == org, Evidence.organisation_id == org,
               EvidenceLink.target_type == target_type, EvidenceLink.target_id == identifier).distinct()
    )]


def upsert_asset(db, org, observation, *, scope_id=None, source_identifier, collector,
                 source_type, parent=None, data_source_id=None, default_instance=None):
    from app.engines.normalisation.identity import canonical_key
    from packageurl import PackageURL

    if observation.parent_asset_id and not parent:
        parent = owned(db, Asset, org, observation.parent_asset_id)
        if parent is None:
            raise ValueError("Parent asset is unavailable")
    if parent and parent.scope_id != scope_id:
        raise ValueError("Parent asset belongs to a different assessment scope")
    package = PackageURL.from_string(observation.purl) if observation.purl else None
    version = observation.version or (package.version if package else None)
    if package and package.version and observation.version and observation.version != package.version:
        raise ValueError("Version disagrees with Package URL")
    if version and len(version) > 128:
        raise ValueError("Package version exceeds inventory field length")
    deployment = observation.deployment_id or observation.source_id
    if deployment:
        instance = f"{deployment}:{parent.id if parent else ''}"
    elif parent:
        instance = parent.id
    elif default_instance:
        instance = default_instance
    else:
        instance = uuid.uuid4()
    key = canonical_key(observation, f"{scope_id}:{instance}")
    asset = db.scalar(scoped(Asset, org).where(Asset.canonical_key == key))
    now = datetime.now(UTC)
    if asset is None:
        asset = Asset(organisation_id=org, canonical_key=key, first_seen_at=now, scope_id=scope_id,
                      asset_type=observation.asset_type, name=observation.name)
        db.add(asset)
    asset.name = observation.name
    asset.purl = observation.purl or asset.purl
    asset.cpe = observation.cpe or asset.cpe
    asset.version = version or asset.version
    asset.deployment_id = deployment or asset.deployment_id
    asset.parent_asset_id = parent.id if parent else None
    if asset.deployment_state != "observed_deployed":
        asset.deployment_state = observation.deployment_state
    asset.environment = observation.environment or asset.environment
    if observation.external_exposure != "unknown" or not asset.external_exposure:
        asset.external_exposure = observation.external_exposure
    asset.attributes = {**(asset.attributes or {}), **observation.attributes}
    if observation.vendor:
        asset.attributes = {**asset.attributes, "vendor": observation.vendor}
    asset.last_seen_at = now
    asset.status = "active" if asset.deployment_state == "observed_deployed" else "unverified"
    db.flush()
    observation_payload = observation.model_dump(mode="json")
    record_evidence(db, organisation_id=org, source_type=source_type, source_identifier=source_identifier[:512],
                    collector=collector, data_source_id=data_source_id, scope_id=scope_id,
                    content=observation_payload, file_paths=observation.locations,
                    kind="assertion" if source_type in {"manual", "csv", "json", "infra"} else "observation",
                    link_to=[("asset", asset.id, "observed")])
    if asset.asset_type == "application":
        application = db.scalar(scoped(Application, org).where(Application.asset_id == asset.id))
        if not application:
            application = Application(organisation_id=org, asset_id=asset.id)
            db.add(application)
        application.languages = asset.attributes.get("languages", application.languages)
        application.frameworks = asset.attributes.get("frameworks", application.frameworks)
    if asset.asset_type in {"server", "virtual_machine"} and source_type == "osquery":
        host = db.scalar(scoped(Host, org).where(Host.asset_id == asset.id))
        if not host:
            host = Host(organisation_id=org, asset_id=asset.id)
            db.add(host)
        for field in ("hostname", "os_name", "os_version", "hardware", "network_interfaces", "listening_services"):
            if field in asset.attributes:
                setattr(host, field, asset.attributes[field])
    if asset.asset_type in {"library", "framework", "runtime"} or package:
        component = db.scalar(scoped(SoftwareComponent, org).where(SoftwareComponent.asset_id == asset.id))
        if not component:
            component = SoftwareComponent(organisation_id=org, asset_id=asset.id)
            db.add(component)
        component.name = asset.name
        component.version = asset.version
        component.ecosystem = package.type if package else component.ecosystem
        component.purl = asset.purl
        component.host_or_app_asset_id = asset.parent_asset_id
        component.declared_only = asset.deployment_state != "observed_deployed"
        component.locations = sorted(set(component.locations or []) | set(observation.locations))
        component.licenses = sorted(set(component.licenses or []) | set(observation.licenses))
    return asset
