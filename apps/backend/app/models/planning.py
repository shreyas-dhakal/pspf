"""Treatment, projects, targets, roadmaps, rationalisation, reports."""
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, OrgScopedMixin, fk, json_col, status_col


class TreatmentOption(Base, OrgScopedMixin):
    __tablename__ = "treatment_options"
    scenario_id: Mapped[uuid.UUID | None] = fk("risk_scenarios")
    kind: Mapped[str] = mapped_column(String(32))
    # patch|upgrade|replace|retire|consolidate|isolate|restrict_access|improve_monitoring|extended_support|compensating|accept
    description: Mapped[str] = mapped_column(Text)
    asset_ids: Mapped[list | None] = json_col()
    justification: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict | None] = json_col()  # prerequisites, impact, estimates (null = unavailable), verification, rollback
    effort_low: Mapped[float | None] = mapped_column(Float)
    effort_expected: Mapped[float | None] = mapped_column(Float)
    effort_high: Mapped[float | None] = mapped_column(Float)
    cost_low: Mapped[float | None] = mapped_column(Float)
    cost_high: Mapped[float | None] = mapped_column(Float)
    expected_risk_reduction: Mapped[float | None] = mapped_column(Float)
    eliminates_legacy: Mapped[bool] = mapped_column(Boolean, default=False)  # isolation reduces risk but not legacy count
    generated_by: Mapped[str] = mapped_column(String(32), default="rules")  # rules|ai|manual
    status: Mapped[str] = status_col("proposed")  # proposed|approved|rejected|in_progress|implemented|verified
    owner_id: Mapped[uuid.UUID | None] = fk("users")
    due_date: Mapped[date | None] = mapped_column(Date)


class TreatmentAction(Base, OrgScopedMixin):
    __tablename__ = "treatment_actions"
    option_id: Mapped[uuid.UUID] = fk("treatment_options", nullable=False)
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = status_col("todo")
    owner_id: Mapped[uuid.UUID | None] = fk("users")
    due_date: Mapped[date | None] = mapped_column(Date)
    verification_evidence_id: Mapped[uuid.UUID | None] = fk("evidence_records")


class RemediationProject(Base, OrgScopedMixin):
    __tablename__ = "remediation_projects"
    scope_id: Mapped[uuid.UUID | None] = fk("assessment_scopes")
    name: Mapped[str] = mapped_column(String(255))
    option_ids: Mapped[list | None] = json_col()
    asset_ids: Mapped[list | None] = json_col()
    risk_scenario_ids: Mapped[list | None] = json_col()
    cost: Mapped[float | None] = mapped_column(Float)
    effort_low: Mapped[float | None] = mapped_column(Float)
    effort_expected: Mapped[float | None] = mapped_column(Float)
    effort_high: Mapped[float | None] = mapped_column(Float)
    duration_weeks: Mapped[int | None] = mapped_column(Integer)
    risk_reduction: Mapped[float | None] = mapped_column(Float)
    legacy_reduction: Mapped[int | None] = mapped_column(Integer)
    depends_on: Mapped[list | None] = json_col()
    mutually_exclusive_with: Mapped[list | None] = json_col()
    required_teams: Mapped[list | None] = json_col()
    mandatory: Mapped[bool] = mapped_column(Boolean, default=False)
    deadline: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = status_col("candidate")  # candidate|selected|approved|in_progress|done


class ReductionTarget(Base, OrgScopedMixin):
    __tablename__ = "reduction_targets"
    scope_id: Mapped[uuid.UUID | None] = fk("assessment_scopes")
    kind: Mapped[str] = mapped_column(String(48))
    description: Mapped[str] = mapped_column(Text)
    baseline_snapshot: Mapped[dict] = json_col(nullable=False)  # frozen counting methodology + values
    target_value: Mapped[float | None] = mapped_column(Float)
    due_date: Mapped[date | None] = mapped_column(Date)
    origin: Mapped[str] = mapped_column(String(16), default="user")  # user|proposed
    status: Mapped[str] = status_col("draft")


class Roadmap(Base, OrgScopedMixin):
    __tablename__ = "roadmaps"
    scope_id: Mapped[uuid.UUID | None] = fk("assessment_scopes")
    name: Mapped[str] = mapped_column(String(255))
    scenario: Mapped[str] = mapped_column(String(16), default="expected")  # optimistic|expected|conservative
    constraints: Mapped[dict] = json_col(nullable=False)  # budget, capacity, horizon, windows
    solver_result: Mapped[dict | None] = json_col()  # status, objective, selected ids, schedule
    status: Mapped[str] = status_col("draft")


class RoadmapMilestone(Base, OrgScopedMixin):
    __tablename__ = "roadmap_milestones"
    roadmap_id: Mapped[uuid.UUID] = fk("roadmaps", nullable=False)
    project_id: Mapped[uuid.UUID | None] = fk("remediation_projects")
    name: Mapped[str] = mapped_column(String(255))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = status_col("planned")


class RationalisationCandidate(Base, OrgScopedMixin):
    __tablename__ = "rationalisation_candidates"
    scope_id: Mapped[uuid.UUID | None] = fk("assessment_scopes")
    application_asset_ids: Mapped[list] = json_col(nullable=False)
    signals: Mapped[dict] = json_col(nullable=False)  # capability match, similarity score (candidate-only), stack overlap, deps
    unique_capabilities: Mapped[list | None] = json_col()
    options: Mapped[list | None] = json_col()
    required_information: Mapped[list | None] = json_col()
    next_steps: Mapped[list | None] = json_col()
    review_status: Mapped[str] = status_col("candidate")  # candidate|verified|rejected|actioned


class Report(Base, OrgScopedMixin):
    __tablename__ = "reports"
    scope_id: Mapped[uuid.UUID | None] = fk("assessment_scopes")
    report_type: Mapped[str] = mapped_column(String(48))
    version: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(512))
    content: Mapped[dict | None] = json_col()  # editable structured plan content
    status: Mapped[str] = status_col("draft")  # draft|in_review|approved|exported
    storage_keys: Mapped[dict | None] = json_col()  # {pdf, csv, json}
    policy_version_id: Mapped[uuid.UUID | None] = fk("policy_versions")
    data_freshness: Mapped[dict | None] = json_col()
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
