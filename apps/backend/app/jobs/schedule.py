"""Periodic schedule. Agents add entries: celery_app.conf.beat_schedule["name"] = {"task": ..., "schedule": seconds}."""

from app.engines.monitoring import tasks as _monitoring_tasks  # noqa: E402,F401
from app.jobs.celery_app import celery_app  # noqa: E402

# Risk/policy agent: periodic monitoring sweep (stale evidence, expiring acceptances, overdue remediation,
# missing information, policy deadlines) - one tracked job per organisation every 6 hours.
celery_app.conf.beat_schedule["monitoring-sweep"] = {
    "task": "app.engines.monitoring.tasks.sweep_all", "schedule": 6 * 3600}

from app.jobs import sync_intelligence as _discovery_sync  # noqa: E402,F401

celery_app.conf.beat_schedule.update({
    "discovery-intelligence-refresh": {
        "task": "app.jobs.discovery.sync_intelligence", "schedule": 86400.0},
    "discovery-cleanup-uploads": {
        "task": "app.jobs.discovery.cleanup_uploads", "schedule": 900.0},
})
