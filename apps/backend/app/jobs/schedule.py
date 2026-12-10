"""Periodic schedule. Agents add entries: celery_app.conf.beat_schedule["name"] = {"task": ..., "schedule": seconds}."""

from app.engines.monitoring import tasks as _monitoring_tasks  # noqa: E402,F401
from app.jobs.celery_app import celery_app  # noqa: E402

# Risk/policy agent: periodic monitoring sweep (stale evidence, expiring acceptances, overdue remediation,
# missing information, policy deadlines) - one tracked job per organisation every 6 hours.
celery_app.conf.beat_schedule["monitoring-sweep"] = {
    "task": "app.engines.monitoring.tasks.sweep_all", "schedule": 6 * 3600}
