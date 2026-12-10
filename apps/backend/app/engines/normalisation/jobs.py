import hashlib
import uuid
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import select

from app.collectors.inventory import (cyclone_components, json_document, osquery_components, osquery_hosts,
                                     read_inventory, repository_context, spdx_components)
from app.collectors.security import extract_repository
from app.collectors.tools import clone_repository, scan_sbom, syft_sbom
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.engines.legacy_classification.store import context_for_organisation, recompute
from app.engines.lifecycle.client import lifecycle_data
from app.engines.lifecycle.client import freshness
from app.engines.lifecycle.resolve import resolve_asset, slug_for
from app.engines.normalisation.identity import Observation
from app.engines.normalisation.snapshots import create_snapshot, snapshot_coverage
from app.engines.normalisation.store import lock_org, owned, scoped, upsert_asset
from app.engines.vulnerability.feeds import cached_osv, feed_update, sync_epss, sync_kev, sync_nvd
from app.engines.vulnerability.scanner_matches import grype_matches, trivy_matches
from app.engines.vulnerability.store import (gather, lock_vulnerabilities, matches_to_assets, observation_rows,
                                             record_findings)
from app.jobs.celery_app import JobCancelled, JobContext, register
from app.models import Asset, AssetRelationship, DataSource, ImportJob, Job, ScanJob, ScanSnapshot


def storage_dir(org):
    return Path(get_settings().storage_root).resolve() / "discovery" / str(org)


def check_cancel(ctx):
    with SessionLocal() as db:
        status = db.scalar(select(Job.status).where(Job.id == ctx.job.id, Job.organisation_id == ctx.organisation_id))
    if status == "cancelled":
        raise JobCancelled()


def report_progress(ctx, fraction, message):
    with SessionLocal() as db:
        job = owned(db, Job, ctx.organisation_id, ctx.job.id)
        if job:
            JobContext(db, job).progress(fraction, message)


def completed_snapshot(ctx):
    return ctx.db.scalar(scoped(ScanSnapshot, ctx.organisation_id).join(
        ScanJob, ScanJob.id == ScanSnapshot.scan_job_id,
    ).where(ScanJob.organisation_id == ctx.organisation_id, ScanJob.job_id == ctx.job.id))


def asset_list(ctx):
    query = scoped(Asset, ctx.organisation_id).where(Asset.status != "retired").order_by(Asset.id)
    if ctx.job.scope_id:
        query = query.where(Asset.scope_id == ctx.job.scope_id)
    if ctx.params.get("asset_id"):
        query = query.where(Asset.id == uuid.UUID(ctx.params["asset_id"]))
    return list(ctx.db.scalars(query))


def target_snapshot(ctx, name, tool, assets, findings=None, methods=None, scanner_errors=None):
    scan = ScanJob(organisation_id=ctx.organisation_id, job_id=ctx.job.id, scope_id=ctx.job.scope_id,
                   tool=tool, target=name[:1024])
    ctx.db.add(scan)
    ctx.db.flush()
    return create_snapshot(ctx.db, ctx.organisation_id, scan, name, assets, findings, methods, scanner_errors)


def result_for(ctx, snapshot):
    coverage = snapshot_coverage(snapshot)
    if coverage["warnings"]:
        ctx.job.message = coverage["warnings"][0]
    return {"snapshot_id": str(snapshot.id), "asset_count": snapshot.asset_count, **coverage}


def import_input(ctx, workdir, source):
    kind = source.kind
    path = storage_dir(ctx.organisation_id) / source.storage_key if source.storage_key else None
    if kind in {"csv", "json", "infra"}:
        return read_inventory(path, kind), None, {}, {}
    if kind == "osquery":
        return osquery_hosts(path), None, {}, {}
    cancel = lambda: check_cancel(ctx)
    root, results, errors = None, {}, {}
    if kind in {"repo_zip", "git"}:
        if kind == "git":
            path = clone_repository(source.config["url"], workdir, cancel)
        repository = workdir / "checkout"
        repository.mkdir()
        extract_repository(path, repository)
        raw, data = syft_sbom(repository, workdir, cancel)
        observations = cyclone_components(data)
        root = Observation(name=source.name, asset_type="application", deployment_state="declared",
                           attributes=repository_context(repository, observations))
        temporary = workdir / "repository.cdx.json"
        temporary.write_bytes(raw)
        results, errors = scan_sbom(temporary, workdir, cancel)
    elif kind == "docker_image":
        image = source.config["image"]
        raw, data = syft_sbom(image, workdir, cancel, image=True)
        observations = cyclone_components(data)
        root = Observation(name=image.split("@")[0], asset_type="container", version=image.split("@")[1],
                           deployment_state="declared", attributes={"image_reference": image})
        temporary = workdir / "image.cdx.json"
        temporary.write_bytes(raw)
        results, errors = scan_sbom(temporary, workdir, cancel)
    else:
        data = json_document(path)
        observations = cyclone_components(data) if kind == "cyclonedx" else spdx_components(data)
        primary = (data.get("metadata") or {}).get("component") or {}
        root = Observation(name=primary.get("name") or source.name, asset_type="application",
                           version=primary.get("version"), deployment_state="declared")
        results, errors = scan_sbom(path, workdir, cancel)
    return observations, root, results, errors


def import_host(ctx, hostname, queries, common):
    os_info = next(iter(queries.get("os_version", [])), {})
    details = {
        "hostname": hostname, "os_name": os_info.get("name"), "os_version": os_info.get("version"),
        "hardware": next(iter(queries.get("hardware", [])), {}),
        "network_interfaces": queries.get("network_interfaces", []),
        "listening_services": queries.get("listening_services", []),
        "running_services": [row for query in ("systemd_units", "launchd", "services") for row in queries.get(query, [])],
    }
    host = upsert_asset(ctx.db, ctx.organisation_id, Observation(
        name=hostname, asset_type="server", deployment_id=hostname, deployment_state="observed_deployed",
        attributes=details), **common)
    children = list(osquery_components(queries))
    if os_info.get("name"):
        children.append(Observation(name=os_info["name"], version=os_info.get("version"), asset_type="operating_system",
                                    deployment_state="observed_deployed"))
    return [host, *(upsert_asset(ctx.db, ctx.organisation_id, item, parent=host, **common) for item in children)]


def add_services(ctx, root, common):
    by_file = {}
    assets = []
    for service in root.attributes.get("declared_services", []):
        kind = service["kind"]
        identifier = hashlib.sha256(f"{service['path']}:{kind}:{service['name']}".encode()).hexdigest()
        name = service["name"][:512]
        asset = upsert_asset(ctx.db, ctx.organisation_id, Observation(
            name=name, asset_type="container", source_id=identifier,
            deployment_state="declared", attributes=service, locations=[service["path"]]), parent=root, **common)
        assets.append(asset)
        by_file[(service["path"], service["name"])] = asset
    org = ctx.organisation_id
    for asset in assets:
        targets = [by_file.get((asset.attributes["path"], name)) for name in asset.attributes.get("depends_on", [])]
        for source, target in [(root, asset), *((asset, target) for target in targets if target)]:
            conditions = {"source_node_type": "asset", "source_node_id": source.id, "target_node_type": "asset",
                          "target_node_id": target.id, "rel_type": "DEPENDS_ON"}
            existing = ctx.db.scalar(scoped(AssetRelationship, org).filter_by(**conditions))
            if not existing:
                ctx.db.add(AssetRelationship(organisation_id=org, **conditions, provenance="observed",
                                             attributes={"deployment_state": "declared", "source": "manifest"}))
    return assets


@register("discovery.import")
def run_import(ctx):
    try:
        return _run_import(ctx)
    except Exception:
        ctx.db.rollback()
        raise


def _run_import(ctx):
    previous = completed_snapshot(ctx)
    if previous:
        return result_for(ctx, previous)
    db, org = ctx.db, ctx.organisation_id
    source = owned(db, DataSource, org, uuid.UUID(ctx.params["source_id"]))
    if not source:
        raise ValueError("Import source unavailable")
    config = source.config or {}
    path = storage_dir(org) / source.storage_key if source.storage_key else None
    ctx.progress(0.1, "Reading inventory source")
    with TemporaryDirectory(prefix="legacyintel-discovery-") as directory:
        payload, root, scans, errors = import_input(ctx, Path(directory), source)
    ctx.progress(0.65, "Recording inventory and evidence")
    lock_org(db, org)
    if previous := completed_snapshot(ctx):
        return result_for(ctx, previous)
    source_key = f"{source.kind}:{config['source_key']}"
    source_type = {"repo_zip": "scanner", "git": "scanner", "docker_image": "scanner",
                   "spdx": "sbom", "cyclonedx": "sbom"}.get(source.kind, source.kind)
    common = dict(scope_id=ctx.job.scope_id, source_identifier=source_key, source_type=source_type,
                  collector="syft" if source_type == "scanner" else source.kind, data_source_id=source.id)
    if source.kind == "osquery":
        assets = [asset for hostname, queries in payload.items() for asset in import_host(ctx, hostname, queries, common)]
    else:
        parent = config.get("asset_id")
        parent = owned(db, Asset, org, uuid.UUID(parent)) if parent else None
        if config.get("asset_id") and not parent:
            raise ValueError("Import target asset unavailable")
        assets = []
        if not parent and root:
            parent = upsert_asset(db, org, root, default_instance=source_key, **common)
            assets.append(parent)
            assets.extend(add_services(ctx, parent, common))
        for index, item in enumerate(payload):
            if root and item.deployment_state == "unknown":
                item.deployment_state = "declared"
            assets.append(upsert_asset(db, org, item, parent=parent, **common, default_instance=f"{source_key}:{index}"))
    matches = [*grype_matches(scans.get("grype", {})), *trivy_matches(scans.get("trivy", {}))]
    grouped = gather(db, matches_to_assets(assets, matches)) if scans else {}
    findings = observation_rows(grouped) if scans else None
    snapshot = target_snapshot(ctx, source_key, common["collector"], assets, findings, sorted(scans), errors)
    if grouped:
        record_findings(db, org, snapshot, grouped, findings)
    summary = result_for(ctx, snapshot)
    db.add(ImportJob(organisation_id=org, job_id=ctx.job.id, scope_id=ctx.job.scope_id, data_source_id=source.id,
                     summary=summary))
    check_cancel(ctx)
    db.commit()
    if path:
        path.unlink(missing_ok=True)
    return summary


@register("discovery.lifecycle")
def refresh_lifecycle(ctx):
    try:
        ctx.progress(0.05, "Refreshing lifecycle catalogue")
        db, org = ctx.db, ctx.organisation_id
        catalog, _ = lifecycle_data(db)
        assets = asset_list(ctx)
        ids = [row.id for row in assets]
        slugs = sorted({slug for asset in assets if (slug := slug_for(asset, catalog))})
        db.commit()
        count, cache = 0, {}
        for index, slug in enumerate(slugs):
            ctx.progress(0.1 + 0.5 * index / len(slugs), "Fetching lifecycle releases")
            cache[slug] = lifecycle_data(db, slug)
        ctx.progress(0.65, "Recording lifecycle assessments")
        lock_org(db, org)
        for index, identifier in enumerate(ids):
            if index % 10 == 0:
                report_progress(ctx, 0.65 + 0.3 * index / len(ids), "Resolving product lifecycle")
            asset = owned(db, Asset, org, identifier, lock=True)
            if asset:
                resolve_asset(db, org, asset, catalog, cache)
                count += 1
        check_cancel(ctx)
        db.commit()
        return {"assets_resolved": count, "catalogue_available": catalog is not None}
    except Exception:
        ctx.db.rollback()
        raise


@register("discovery.legacy")
def refresh_legacy(ctx):
    try:
        ctx.progress(0.05, "Loading accepted organisational evidence")
        db, org = ctx.db, ctx.organisation_id
        context = context_for_organisation(db, org)
        assets = asset_list(ctx)
        counts = {}
        for index, asset in enumerate(assets):
            if index % 10 == 0:
                report_progress(ctx, 0.1 + 0.85 * index / len(assets), "Evaluating legacy criteria")
            owned(db, Asset, org, asset.id, lock=True)
            state = recompute(db, org, asset, context.get(str(asset.id), [])).state
            counts[state] = counts.get(state, 0) + 1
        check_cancel(ctx)
        db.commit()
        return {"classifications": counts}
    except Exception:
        ctx.db.rollback()
        raise


@register("discovery.vulnerabilities")
def refresh_vulnerabilities(ctx):
    try:
        return _refresh_vulnerabilities(ctx)
    except Exception:
        ctx.db.rollback()
        raise


def _refresh_vulnerabilities(ctx):
    previous = completed_snapshot(ctx)
    if previous:
        return result_for(ctx, previous)
    ctx.progress(0.05, "Preparing software component inventory")
    db, org = ctx.db, ctx.organisation_id
    assets = [asset for asset in asset_list(ctx) if asset.purl]
    unique = sorted({asset.purl for asset in assets})
    pairs, assessed_count, failed = [], 0, 0
    by_purl = {}
    for asset in assets:
        by_purl.setdefault(asset.purl, []).append(asset)
    for index, purl in enumerate(unique):
        ctx.progress(0.1 + 0.65 * index / len(unique), "Matching package versions against OSV")
        matches, assessed = cached_osv(db, purl)
        if assessed is True:
            assessed_count += 1
        elif assessed is False:
            failed += 1
        pairs.extend((asset, match) for asset in by_purl[purl] for match in matches)
    ctx.progress(0.8, "Recording scoped findings and advisory evidence")
    lock_org(db, org)
    if previous := completed_snapshot(ctx):
        return result_for(ctx, previous)
    grouped = gather(db, pairs)
    observations = observation_rows(grouped)
    key = f"osv:{ctx.params.get('asset_id') or 'inventory'}"
    if failed:
        key += f":partial:{ctx.job.id}"
    if assessed_count or failed:
        source = freshness(db, "osv")
        source.last_attempt_at = datetime.now(UTC)
        source.status = "partial" if assessed_count and failed else "error" if failed else "fresh"
        if assessed_count and not failed:
            source.last_success_at = source.last_attempt_at
        source.detail = None
    errors = {"osv": "Some package lookups failed"} if failed else {}
    snapshot = target_snapshot(ctx, key, "osv", assets, observations, ["osv"] if assessed_count else [], errors)
    record_findings(db, org, snapshot, grouped, observations)
    result = result_for(ctx, snapshot)
    check_cancel(ctx)
    db.commit()
    return {**result, "packages_assessed": assessed_count, "packages_unassessed": len(unique) - assessed_count}


@register("discovery.feeds")
def refresh_public_feeds(ctx):
    ctx.progress(0.05, "Refreshing public vulnerability feeds")
    results = {}
    for index, (source, operation) in enumerate((("kev", sync_kev), ("epss", sync_epss), ("nvd", sync_nvd))):
        with SessionLocal() as db:
            lock_vulnerabilities(db)
            def update():
                with db.begin_nested():
                    return operation(db)
            results[source] = feed_update(db, source, update)
            db.commit()
        ctx.progress(0.25 * (index + 1), f"Processed {source}")
    return results
