"""Refresh public intelligence and enqueue organisation-scoped assessments."""
import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import String, select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.engines.lifecycle.client import freshness, lifecycle_data
from app.engines.normalisation.store import dispatch_job, lock_org
from app.engines.vulnerability.feeds import feed_update, grype_db_available, sync_epss, sync_grype, sync_kev, sync_nvd
from app.engines.vulnerability.store import lock_vulnerabilities
from app.jobs.celery_app import celery_app, create_job
from app.models import Asset, DataSource, Job, Organisation, SourceFreshness


def refresh_lifecycle_catalogue(db, force):
    cached_products = [row.detail["slug"] for row in db.scalars(select(SourceFreshness).where(
        SourceFreshness.source.like("eol:%"), SourceFreshness.detail.is_not(None)))
                       if row.detail.get("slug")]
    catalog, checked = lifecycle_data(db, refresh=force)
    row = freshness(db, "endoflife")
    catalogue_row = freshness(db, "eol:catalog")
    row.last_attempt_at = catalogue_row.last_attempt_at
    row.last_success_at = checked
    row.status = catalogue_row.status
    row.detail = {"products": len(catalog or []), "tracked_products": len(cached_products)}
    db.commit()
    for slug in sorted(cached_products):
        lifecycle_data(db, slug, refresh=force)
        db.commit()
    return {"status": row.status, **row.detail}


def schedule_assessments(force=False):
    with SessionLocal() as db:
        organisation_ids = list(db.scalars(select(Organisation.id).where(
            Organisation.id.in_(select(Asset.organisation_id).where(Asset.status != "retired"))).order_by(Organisation.id)))
    counts = {}
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M" if force else "%Y-%m-%d")
    for org in organisation_ids:
        for kind in ("discovery.lifecycle", "discovery.vulnerabilities"):
            with SessionLocal() as db:
                lock_org(db, org)
                job = create_job(db, org, kind, idempotency_key=f"daily:{kind}:{stamp}")
                if dispatch_job(org, job.id):
                    counts[kind] = counts.get(kind, 0) + 1
    return counts


def sync_intelligence(force=False, enqueue_orgs=True):
    summaries = {}
    with SessionLocal() as db:
        summaries["endoflife"] = refresh_lifecycle_catalogue(db, force)
    for source, operation in (("kev", sync_kev), ("epss", sync_epss), ("nvd", sync_nvd), ("grype_db", None)):
        with SessionLocal() as db:
            if source != "grype_db":
                lock_vulnerabilities(db)
            run = (lambda: operation(db)) if operation else sync_grype
            def saved_operation():
                with db.begin_nested():
                    return run()
            force_source = force or (source == "grype_db" and not grype_db_available())
            summaries[source] = feed_update(db, source, saved_operation, force=force_source)
            db.commit()
    if enqueue_orgs:
        summaries["organisation_jobs"] = schedule_assessments(force)
    return summaries


@celery_app.task(name="app.jobs.discovery.sync_intelligence")
def periodic_sync():
    return sync_intelligence()


@celery_app.task(name="app.jobs.discovery.cleanup_uploads")
def cleanup_uploads():
    settings = get_settings()
    root = Path(settings.storage_root).resolve() / "discovery"
    cutoff = datetime.now(UTC) - timedelta(hours=settings.temp_retention_hours)
    removed = 0
    if not root.is_dir():
        return removed
    for directory in root.iterdir():
        if not directory.is_dir() or directory.is_symlink():
            continue
        try:
            org = UUID(directory.name)
        except ValueError:
            continue
        with SessionLocal() as db:
            active = set()
            query = select(DataSource.storage_key).where(
                DataSource.organisation_id == org, DataSource.storage_key.is_not(None)).join(
                Job, Job.params["source_id"].as_string() == DataSource.id.cast(String))
            for key in db.scalars(query.where(Job.organisation_id == org, Job.status.in_(["queued", "running"]))):
                active.add(key)
        for path in directory.iterdir():
            try:
                if path.name not in active and path.is_file() and datetime.fromtimestamp(path.stat().st_mtime, UTC) < cutoff:
                    path.unlink(missing_ok=True)
                    removed += 1
            except FileNotFoundError:
                continue
    return removed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Bypass the source refresh intervals")
    parser.add_argument("--public-feeds-only", action="store_true", help="Refresh public feeds without submitting org jobs")
    args = parser.parse_args()
    result = sync_intelligence(force=args.force, enqueue_orgs=not args.public_feeds_only)
    print(json.dumps(result, indent=2, default=str))
    raise SystemExit(int(any(isinstance(source, dict) and source.get("status") == "error" for source in result.values())))
