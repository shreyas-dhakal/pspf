"""Assets, components, products, lifecycle, vulnerabilities, legacy classification. Contract owned by lead; logic by discovery agent."""
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, OrgScopedMixin, TimestampMixin, fk, json_col, status_col


class TechnologyProduct(Base, IdMixin, TimestampMixin):
    """Global canonical product (vendor/product/aliases). Not org-owned."""
    __tablename__ = "technology_products"
    vendor: Mapped[str | None] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(255), index=True)
    eol_slug: Mapped[str | None] = mapped_column(String(128), index=True)  # endoflife.date product id
    category: Mapped[str | None] = mapped_column(String(48))
    aliases: Mapped[list | None] = json_col()
    cpe_vendor_product: Mapped[str | None] = mapped_column(String(255))


class TechnologyVersion(Base, IdMixin, TimestampMixin):
    __tablename__ = "technology_versions"
    __table_args__ = (UniqueConstraint("product_id", "version"),)
    product_id: Mapped[uuid.UUID] = fk("technology_products", nullable=False)
    version: Mapped[str] = mapped_column(String(128))
    cycle: Mapped[str | None] = mapped_column(String(64))  # endoflife.date release cycle
    released_at: Mapped[date | None] = mapped_column(Date)


class Asset(Base, OrgScopedMixin):
    """Canonical deployed asset/instance. Applications, hosts, components share this table via `asset_type`."""
    __tablename__ = "assets"
    scope_id: Mapped[uuid.UUID | None] = fk("assessment_scopes")
    asset_type: Mapped[str] = mapped_column(String(32), index=True)
    # application|operating_system|runtime|framework|library|database|container|server|virtual_machine|
    # network_equipment|protocol|cloud_service|third_party_system|hardware|custom
    name: Mapped[str] = mapped_column(String(512), index=True)
    canonical_key: Mapped[str] = mapped_column(String(1024), index=True)  # purl/CPE/deployment-identity based
    purl: Mapped[str | None] = mapped_column(String(1024), index=True)
    cpe: Mapped[str | None] = mapped_column(String(1024))
    product_id: Mapped[uuid.UUID | None] = fk("technology_products")
    version_id: Mapped[uuid.UUID | None] = fk("technology_versions")
    version: Mapped[str | None] = mapped_column(String(128))
    parent_asset_id: Mapped[uuid.UUID | None] = fk("assets")  # e.g. component -> host/app deployment
    deployment_id: Mapped[str | None] = mapped_column(String(255), index=True)
    deployment_state: Mapped[str] = status_col("declared")  # declared|observed_deployed|unknown
    environment: Mapped[str | None] = mapped_column(String(32))
    external_exposure: Mapped[str] = mapped_column(String(16), default="unknown")  # public|internal|isolated|unknown
    business_owner_id: Mapped[uuid.UUID | None] = fk("business_owners")
    attributes: Mapped[dict | None] = json_col()
    first_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = status_col("active")  # active|retired|unverified


class Application(Base, OrgScopedMixin):
    __tablename__ = "applications"
    asset_id: Mapped[uuid.UUID] = fk("assets", nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    languages: Mapped[list | None] = json_col()
    frameworks: Mapped[list | None] = json_col()
    is_custom: Mapped[bool] = mapped_column(Boolean, default=False)
    managed_on_behalf_of: Mapped[str | None] = mapped_column(String(255))  # government entity, if applicable


class Host(Base, OrgScopedMixin):
    __tablename__ = "hosts"
    asset_id: Mapped[uuid.UUID] = fk("assets", nullable=False)
    hostname: Mapped[str | None] = mapped_column(String(255), index=True)
    os_name: Mapped[str | None] = mapped_column(String(128))
    os_version: Mapped[str | None] = mapped_column(String(128))
    hardware: Mapped[dict | None] = json_col()
    network_interfaces: Mapped[list | None] = json_col()
    listening_services: Mapped[list | None] = json_col()


class SoftwareComponent(Base, OrgScopedMixin):
    __tablename__ = "software_components"
    asset_id: Mapped[uuid.UUID] = fk("assets", nullable=False)  # the component's own asset row
    host_or_app_asset_id: Mapped[uuid.UUID | None] = fk("assets")
    ecosystem: Mapped[str | None] = mapped_column(String(48))
    name: Mapped[str] = mapped_column(String(512))
    version: Mapped[str | None] = mapped_column(String(128))
    purl: Mapped[str | None] = mapped_column(String(1024), index=True)
    declared_only: Mapped[bool] = mapped_column(Boolean, default=True)  # declared in source vs verified deployed
    licenses: Mapped[list | None] = json_col()
    locations: Mapped[list | None] = json_col()


class AssetRelationship(Base, OrgScopedMixin):
    __tablename__ = "asset_relationships"
    __table_args__ = (UniqueConstraint("organisation_id", "source_node_type", "source_node_id",
                                       "target_node_type", "target_node_id", "rel_type"),)
    source_node_type: Mapped[str] = mapped_column(String(32))
    source_node_id: Mapped[uuid.UUID] = mapped_column(index=True)
    target_node_type: Mapped[str] = mapped_column(String(32))
    target_node_id: Mapped[uuid.UUID] = mapped_column(index=True)
    rel_type: Mapped[str] = mapped_column(String(32))  # DEPENDS_ON|DEPLOYED_ON|COMMUNICATES_WITH|ACCESSES|CONTAINS|...
    provenance: Mapped[str] = mapped_column(String(16), default="observed")  # observed|inferred|confirmed
    review_status: Mapped[str] = status_col("unreviewed")  # unreviewed|confirmed|rejected
    attributes: Mapped[dict | None] = json_col()


class LifecycleRecord(Base, OrgScopedMixin):
    """Versioned lifecycle resolution for an asset. History preserved (is_current flag)."""
    __tablename__ = "lifecycle_records"
    asset_id: Mapped[uuid.UUID] = fk("assets", nullable=False)
    product_id: Mapped[uuid.UUID | None] = fk("technology_products")
    state: Mapped[str] = status_col("unknown")
    # supported|approaching_eos|end_standard_support|extended_support|end_all_verified_support|eol|unknown|conflicting|custom
    standard_support_end: Mapped[date | None] = mapped_column(Date)
    extended_support_end: Mapped[date | None] = mapped_column(Date)
    latest_known_release: Mapped[str | None] = mapped_column(String(128))
    source: Mapped[str | None] = mapped_column(String(128))
    source_conflict: Mapped[dict | None] = json_col()
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, index=True)


class VendorSupportRecord(Base, OrgScopedMixin):
    """Organisation-specific support entitlement / manual vendor evidence override."""
    __tablename__ = "vendor_support_records"
    asset_id: Mapped[uuid.UUID | None] = fk("assets")
    product_id: Mapped[uuid.UUID | None] = fk("technology_products")
    provider: Mapped[str] = mapped_column(String(255))
    entitlement: Mapped[str] = mapped_column(String(48))  # standard|extended|custom|none_verified
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    evidence_id: Mapped[uuid.UUID | None] = fk("evidence_records")


class VulnerabilityRecord(Base, IdMixin, TimestampMixin):
    """Global deduplicated vulnerability (aliases merged). Not org-owned."""
    __tablename__ = "vulnerability_records"
    primary_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    aliases: Mapped[list | None] = json_col()
    summary: Mapped[str | None] = mapped_column(Text)
    cvss_score: Mapped[float | None] = mapped_column(Float)
    cvss_vector: Mapped[str | None] = mapped_column(String(255))
    severity: Mapped[str | None] = mapped_column(String(16))
    kev_listed: Mapped[bool] = mapped_column(Boolean, default=False)
    kev_date_added: Mapped[date | None] = mapped_column(Date)
    epss_score: Mapped[float | None] = mapped_column(Float)
    epss_percentile: Mapped[float | None] = mapped_column(Float)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    modified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    advisory_sources: Mapped[list | None] = json_col()
    affected_ranges: Mapped[list | None] = json_col()
    fixed_versions: Mapped[list | None] = json_col()


class VulnerabilityFinding(Base, OrgScopedMixin):
    __tablename__ = "vulnerability_findings"
    __table_args__ = (UniqueConstraint("organisation_id", "asset_id", "vulnerability_id", "scan_snapshot_id"),)
    asset_id: Mapped[uuid.UUID] = fk("assets", nullable=False)
    vulnerability_id: Mapped[uuid.UUID] = fk("vulnerability_records", nullable=False)
    scan_snapshot_id: Mapped[uuid.UUID | None] = fk("scan_snapshots")
    installed_version: Mapped[str | None] = mapped_column(String(128))
    fixed_versions: Mapped[list | None] = json_col()
    matched_by: Mapped[list | None] = json_col()  # [grype, trivy, osv]
    match_confidence: Mapped[str] = mapped_column(String(16), default="unknown")  # high|medium|low|unknown
    status: Mapped[str] = status_col("open")
    # open|under_review|mitigated|resolved|not_affected|risk_accepted|unknown
    status_justification: Mapped[str | None] = mapped_column(Text)
    change_state: Mapped[str | None] = mapped_column(String(16))  # new|unchanged|changed|resolved


class LegacyClassification(Base, OrgScopedMixin):
    """Append-only classification history (is_current marks latest)."""
    __tablename__ = "legacy_classifications"
    asset_id: Mapped[uuid.UUID] = fk("assets", nullable=False)
    policy_version_id: Mapped[uuid.UUID | None] = fk("policy_versions")
    state: Mapped[str] = status_col("insufficient_information")
    # confirmed_legacy|potential_legacy|not_legacy|insufficient_information|conflicting_evidence
    criteria: Mapped[dict] = json_col(nullable=False)  # {criterion: {value: true|false|unknown, evidence_ids: [...]}}
    explanation: Mapped[str | None] = mapped_column(Text)
    missing_information: Mapped[list | None] = json_col()
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
