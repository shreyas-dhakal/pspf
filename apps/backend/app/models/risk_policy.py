"""Business context, controls, risk, policy engine, approvals."""
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, OrgScopedMixin, TimestampMixin, fk, json_col, status_col


class BusinessDocument(Base, OrgScopedMixin):
    __tablename__ = "business_documents"
    scope_id: Mapped[uuid.UUID | None] = fk("assessment_scopes")
    data_source_id: Mapped[uuid.UUID | None] = fk("data_sources")
    title: Mapped[str] = mapped_column(String(512))
    doc_type: Mapped[str] = mapped_column(String(48), default="other")
    storage_key: Mapped[str] = mapped_column(String(1024))
    content_hash: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = status_col("uploaded")  # uploaded|parsed|embedded|extracted|failed


class BusinessCapability(Base, OrgScopedMixin):
    __tablename__ = "business_capabilities"
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    criticality: Mapped[str] = mapped_column(String(16), default="unknown")
    provenance: Mapped[str] = mapped_column(String(16), default="inferred")  # inferred|confirmed|manual
    review_status: Mapped[str] = status_col("unreviewed")


class BusinessProcess(Base, OrgScopedMixin):
    __tablename__ = "business_processes"
    capability_id: Mapped[uuid.UUID | None] = fk("business_capabilities")
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    criticality: Mapped[str] = mapped_column(String(16), default="unknown")
    data_sensitivity: Mapped[str] = mapped_column(String(32), default="unknown")
    recovery_requirements: Mapped[dict | None] = json_col()  # RTO/RPO as stated in evidence
    is_critical: Mapped[bool | None] = mapped_column(Boolean)  # None = unknown
    provenance: Mapped[str] = mapped_column(String(16), default="inferred")
    review_status: Mapped[str] = status_col("unreviewed")


class BusinessOwner(Base, OrgScopedMixin):
    __tablename__ = "business_owners"
    name: Mapped[str] = mapped_column(String(255))
    email: Mapped[str | None] = mapped_column(String(320))
    role: Mapped[str | None] = mapped_column(String(128))
    user_id: Mapped[uuid.UUID | None] = fk("users")


class ExtractedContextItem(Base, OrgScopedMixin):
    """Any AI/structured extraction: maintenance constraint, risk tolerance, obligation... Always evidence-referenced."""
    __tablename__ = "extracted_context_items"
    item_type: Mapped[str] = mapped_column(String(48))
    payload: Mapped[dict] = json_col(nullable=False)
    evidence_ids: Mapped[list] = json_col(nullable=False)
    review_status: Mapped[str] = status_col("unreviewed")
    model: Mapped[str | None] = mapped_column(String(96))


class MissingInformationItem(Base, OrgScopedMixin):
    __tablename__ = "missing_information_items"
    scope_id: Mapped[uuid.UUID | None] = fk("assessment_scopes")
    question: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    impact_score: Mapped[float] = mapped_column(Float, default=0.0)
    target_type: Mapped[str | None] = mapped_column(String(48))
    target_id: Mapped[uuid.UUID | None] = mapped_column()
    status: Mapped[str] = status_col("open")  # open|answered|dismissed
    answer: Mapped[str | None] = mapped_column(Text)


class SecurityControl(Base, OrgScopedMixin):
    __tablename__ = "security_controls"
    name: Mapped[str] = mapped_column(String(255))
    catalogue: Mapped[str | None] = mapped_column(String(64))  # e.g. ISM
    control_ref: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(Text)


class ControlAssessment(Base, OrgScopedMixin):
    __tablename__ = "control_assessments"
    control_id: Mapped[uuid.UUID] = fk("security_controls", nullable=False)
    asset_id: Mapped[uuid.UUID | None] = fk("assets")
    claimed: Mapped[bool] = mapped_column(Boolean, default=True)
    effectiveness: Mapped[str] = mapped_column(String(16), default="unknown")  # effective|partial|ineffective|unknown
    effectiveness_evidenced: Mapped[bool] = mapped_column(Boolean, default=False)  # only evidenced controls reduce residual risk
    assessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RiskScenario(Base, OrgScopedMixin):
    __tablename__ = "risk_scenarios"
    scope_id: Mapped[uuid.UUID | None] = fk("assessment_scopes")
    title: Mapped[str] = mapped_column(String(512))
    threat_event: Mapped[str] = mapped_column(Text)
    weakness: Mapped[str | None] = mapped_column(Text)
    consequences: Mapped[str | None] = mapped_column(Text)
    affected_asset_ids: Mapped[list | None] = json_col()
    finding_ids: Mapped[list | None] = json_col()
    capability_ids: Mapped[list | None] = json_col()
    control_ids: Mapped[list | None] = json_col()
    owner_id: Mapped[uuid.UUID | None] = fk("business_owners")
    review_status: Mapped[str] = status_col("unreviewed")
    status: Mapped[str] = status_col("open")


class RiskAssessment(Base, OrgScopedMixin):
    """Append-only; is_current marks latest. Dimensions stay separate."""
    __tablename__ = "risk_assessments"
    scenario_id: Mapped[uuid.UUID] = fk("risk_scenarios", nullable=False)
    likelihood: Mapped[int | None] = mapped_column(Integer)  # 1-5
    impact: Mapped[int | None] = mapped_column(Integer)  # 1-5
    inherent_rating: Mapped[str | None] = mapped_column(String(16))
    residual_likelihood: Mapped[int | None] = mapped_column(Integer)
    residual_impact: Mapped[int | None] = mapped_column(Integer)
    residual_rating: Mapped[str | None] = mapped_column(String(16))
    dimensions: Mapped[dict] = json_col(nullable=False)  # severity, exploitation, exposure, lifecycle, criticality, sensitivity, dependencies, controls, confidence
    uncertainties: Mapped[list | None] = json_col()
    explanation: Mapped[dict | None] = json_col()
    escalation_rules_applied: Mapped[list | None] = json_col()
    evidence_quality: Mapped[str] = mapped_column(String(16), default="unknown")
    matrix_config_version: Mapped[str | None] = mapped_column(String(64))
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, index=True)


class PolicyFramework(Base, IdMixin, TimestampMixin):
    __tablename__ = "policy_frameworks"
    key: Mapped[str] = mapped_column(String(96), unique=True)  # e.g. pspf-direction-002-2026
    name: Mapped[str] = mapped_column(String(512))
    jurisdiction: Mapped[str | None] = mapped_column(String(64))
    authority: Mapped[str | None] = mapped_column(String(255))


class PolicyVersion(Base, IdMixin, TimestampMixin):
    __tablename__ = "policy_versions"
    framework_id: Mapped[uuid.UUID] = fk("policy_frameworks", nullable=False)
    version: Mapped[str] = mapped_column(String(64))
    issued_on: Mapped[date | None] = mapped_column(Date)
    source_urls: Mapped[list | None] = json_col()
    source_hash: Mapped[str | None] = mapped_column(String(128))
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)


class PolicyRequirement(Base, IdMixin, TimestampMixin):
    __tablename__ = "policy_requirements"
    policy_version_id: Mapped[uuid.UUID] = fk("policy_versions", nullable=False)
    parent_id: Mapped[uuid.UUID | None] = fk("policy_requirements")
    requirement_key: Mapped[str] = mapped_column(String(96), index=True)
    obligation_type: Mapped[str] = mapped_column(String(24))  # mandatory|recommendation|org_policy|product_recommendation
    text: Mapped[str] = mapped_column(Text)
    authoritative_source: Mapped[str] = mapped_column(String(1024))
    applicability: Mapped[dict | None] = json_col()
    required_evidence: Mapped[list | None] = json_col()
    assessment_method: Mapped[str | None] = mapped_column(String(64))
    deadline: Mapped[date | None] = mapped_column(Date)
    associated_controls: Mapped[list | None] = json_col()
    responsible_role: Mapped[str | None] = mapped_column(String(96))
    review_requirement: Mapped[str | None] = mapped_column(Text)


class RequirementAssessment(Base, OrgScopedMixin):
    """Append-only status history per requirement (is_current = latest)."""
    __tablename__ = "requirement_assessments"
    requirement_id: Mapped[uuid.UUID] = fk("policy_requirements", nullable=False)
    scope_id: Mapped[uuid.UUID | None] = fk("assessment_scopes")
    status: Mapped[str] = status_col("not_assessed")
    # not_assessed|evidence_missing|in_progress|evidence_available|pending_human_review|org_confirmed|not_applicable
    justification: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[uuid.UUID | None] = fk("users")
    reviewed_by: Mapped[uuid.UUID | None] = fk("users")
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, index=True)


class ApprovalRecord(Base, OrgScopedMixin):
    __tablename__ = "approval_records"
    target_type: Mapped[str] = mapped_column(String(48), index=True)  # report|plan|treatment|project|risk_acceptance|requirement
    target_id: Mapped[uuid.UUID] = mapped_column(index=True)
    decision: Mapped[str] = mapped_column(String(16))  # requested|approved|rejected
    decided_by: Mapped[uuid.UUID | None] = fk("users")
    comment: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
