"""Tenancy, identity, scopes, jobs, evidence, audit. Owned by the lead agent."""
import uuid
import os
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, OrgScopedMixin, TimestampMixin, fk, json_col, status_col


class Organisation(Base, IdMixin, TimestampMixin):
    __tablename__ = "organisations"
    name: Mapped[str] = mapped_column(String(255))
    settings: Mapped[dict | None] = json_col()  # risk appetite, AI egress, retention, etc.


class User(Base, IdMixin, TimestampMixin):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(255), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class OrganisationMembership(Base, IdMixin, TimestampMixin):
    __tablename__ = "organisation_memberships"
    __table_args__ = (UniqueConstraint("organisation_id", "user_id"),)
    organisation_id: Mapped[uuid.UUID] = fk("organisations", nullable=False)
    user_id: Mapped[uuid.UUID] = fk("users", nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="analyst")  # owner|admin|analyst|approver|viewer


class UserSession(Base, IdMixin, TimestampMixin):
    __tablename__ = "user_sessions"
    user_id: Mapped[uuid.UUID] = fk("users", nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class AssessmentScope(Base, OrgScopedMixin):
    __tablename__ = "assessment_scopes"
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    scope_definition: Mapped[dict | None] = json_col()
    includes_sogs: Mapped[bool] = mapped_column(Boolean, default=False)  # Systems of Government Significance
    status: Mapped[str] = status_col("active")


class DataSource(Base, OrgScopedMixin):
    __tablename__ = "data_sources"
    scope_id: Mapped[uuid.UUID | None] = fk("assessment_scopes")
    kind: Mapped[str] = mapped_column(String(48))  # csv|json|repo_zip|git|cyclonedx|spdx|docker_image|osquery|manual|document|infra
    name: Mapped[str] = mapped_column(String(255))
    config: Mapped[dict | None] = json_col()  # never store secrets in clear
    storage_key: Mapped[str | None] = mapped_column(String(1024))
    content_hash: Mapped[str | None] = mapped_column(String(128))


class Job(Base, OrgScopedMixin):
    """Unified job record for imports, scans, syncs, AI, optimisation, reports."""
    __tablename__ = "jobs"
    kind: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = status_col("queued")  # queued|running|succeeded|failed|cancelled
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    message: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    params: Mapped[dict | None] = json_col()
    result: Mapped[dict | None] = json_col()
    idempotency_key: Mapped[str | None] = mapped_column(String(128), index=True)
    celery_task_id: Mapped[str | None] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[uuid.UUID | None] = fk("users")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scope_id: Mapped[uuid.UUID | None] = fk("assessment_scopes")


class ImportJob(Base, OrgScopedMixin):
    __tablename__ = "import_jobs"
    job_id: Mapped[uuid.UUID] = fk("jobs", nullable=False)
    data_source_id: Mapped[uuid.UUID | None] = fk("data_sources")
    scope_id: Mapped[uuid.UUID | None] = fk("assessment_scopes")
    summary: Mapped[dict | None] = json_col()


class ScanJob(Base, OrgScopedMixin):
    __tablename__ = "scan_jobs"
    job_id: Mapped[uuid.UUID] = fk("jobs", nullable=False)
    scope_id: Mapped[uuid.UUID | None] = fk("assessment_scopes")
    tool: Mapped[str] = mapped_column(String(32))  # syft|grype|trivy|osquery
    tool_version: Mapped[str | None] = mapped_column(String(64))
    target: Mapped[str | None] = mapped_column(String(1024))
    db_version: Mapped[str | None] = mapped_column(String(128))


class ScanSnapshot(Base, OrgScopedMixin):
    """Immutable point-in-time of inventory + findings used for diffing."""
    __tablename__ = "scan_snapshots"
    scope_id: Mapped[uuid.UUID | None] = fk("assessment_scopes")
    scan_job_id: Mapped[uuid.UUID | None] = fk("scan_jobs")
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    asset_count: Mapped[int] = mapped_column(Integer, default=0)
    finding_count: Mapped[int] = mapped_column(Integer, default=0)
    diff_from_previous: Mapped[dict | None] = json_col()


class Evidence(Base, OrgScopedMixin):
    """First-class evidence. Observed facts and model inferences are separated by `kind`."""
    __tablename__ = "evidence_records"
    kind: Mapped[str] = mapped_column(String(24), default="observation")  # observation|inference|document|assertion
    source_type: Mapped[str] = mapped_column(String(48))  # scanner|advisory|lifecycle|document|manual|osquery|sbom|policy
    source_identifier: Mapped[str] = mapped_column(String(512))
    source_location: Mapped[str | None] = mapped_column(String(2048))
    source_version: Mapped[str | None] = mapped_column(String(128))
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    content: Mapped[dict | None] = json_col()  # structured observation
    text_excerpt: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(128), index=True)
    collector: Mapped[str] = mapped_column(String(128))  # tool or model name
    quality: Mapped[str] = mapped_column(String(16), default="unknown")  # high|medium|low|unknown
    verification_status: Mapped[str] = status_col("unverified")  # unverified|verified|rejected|stale
    file_paths: Mapped[list | None] = json_col()
    reference_ids: Mapped[list | None] = json_col()  # advisory ids, doc refs
    scope_id: Mapped[uuid.UUID | None] = fk("assessment_scopes")
    data_source_id: Mapped[uuid.UUID | None] = fk("data_sources")
    embedding_chunk_id: Mapped[uuid.UUID | None] = fk("document_chunks")


class EvidenceLink(Base, OrgScopedMixin):
    """Links evidence to any entity: (target_type, target_id)."""
    __tablename__ = "evidence_links"
    evidence_id: Mapped[uuid.UUID] = fk("evidence_records", nullable=False)
    target_type: Mapped[str] = mapped_column(String(48), index=True)  # asset|finding|classification|risk|treatment|requirement|...
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    relation: Mapped[str] = mapped_column(String(32), default="supports")  # supports|contradicts|context


class DocumentChunk(Base, OrgScopedMixin):
    __tablename__ = "document_chunks"
    document_id: Mapped[uuid.UUID] = fk("business_documents", nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    # Added by migration a2_0002; N = env EMBEDDING_DIMENSIONS (default 1536) and must match OPENAI_EMBEDDING_MODEL.
    embedding: Mapped[list[float] | None] = mapped_column(Vector(int(os.environ.get("EMBEDDING_DIMENSIONS", "1536"))), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(96))


class AuditEvent(Base, OrgScopedMixin):
    __tablename__ = "audit_events"
    actor_user_id: Mapped[uuid.UUID | None] = fk("users")
    action: Mapped[str] = mapped_column(String(96), index=True)
    target_type: Mapped[str | None] = mapped_column(String(48))
    target_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    detail: Mapped[dict | None] = json_col()
    ip: Mapped[str | None] = mapped_column(String(64))


class Notification(Base, OrgScopedMixin):
    __tablename__ = "notifications"
    user_id: Mapped[uuid.UUID | None] = fk("users")
    kind: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(255))
    body: Mapped[str | None] = mapped_column(Text)
    target_type: Mapped[str | None] = mapped_column(String(48))
    target_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AIUsageLog(Base, OrgScopedMixin):
    __tablename__ = "ai_usage_logs"
    purpose: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(96))
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(24), default="ok")
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(Text)


class SourceFreshness(Base, IdMixin, TimestampMixin):
    """Global (not org-owned) intelligence source freshness: osv, kev, epss, nvd, endoflife, grype_db."""
    __tablename__ = "source_freshness"
    source: Mapped[str] = mapped_column(String(48), unique=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(24), default="never")
    detail: Mapped[dict | None] = json_col()
