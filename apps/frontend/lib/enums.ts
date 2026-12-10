/** Status vocabularies copied verbatim from the backend models (apps/backend/app/models/*). */
export const ASSET_TYPES = ["application", "operating_system", "runtime", "framework", "library", "database", "container", "server", "virtual_machine", "network_equipment", "protocol", "cloud_service", "third_party_system", "hardware", "custom"];
export const INFRA_ASSET_TYPES = ["operating_system", "database", "container", "server", "virtual_machine", "network_equipment", "protocol", "cloud_service", "hardware", "runtime"];
export const EXPOSURE = ["public", "internal", "isolated", "unknown"];
export const ASSET_STATUS = ["active", "retired", "unverified"];
export const DEPLOYMENT_STATE = ["declared", "observed_deployed", "unknown"];
export const LIFECYCLE_STATES = ["supported", "approaching_eos", "end_standard_support", "extended_support", "end_all_verified_support", "eol", "unknown", "conflicting", "custom"];
export const LEGACY_STATES = ["confirmed_legacy", "potential_legacy", "not_legacy", "insufficient_information", "conflicting_evidence"];
export const VULN_STATUS = ["open", "under_review", "mitigated", "resolved", "not_affected", "risk_accepted", "unknown"];
export const SEVERITIES = ["critical", "high", "medium", "low"];
export const REVIEW_STATUS = ["unreviewed", "confirmed", "rejected"];
export const RISK_REVIEW_STATUS = ["unreviewed", "confirmed", "rejected", "needs_information"];
export const RISK_RATINGS = ["critical", "high", "medium", "low"];
export const RISK_STATUS = ["open", "accepted", "closed", "no_longer_applicable"];
export const TREATMENT_KINDS = ["patch", "upgrade", "replace", "retire", "consolidate", "isolate", "restrict_access", "improve_monitoring", "extended_support", "compensating", "accept"];
export const TREATMENT_STATUS = ["proposed", "approved", "rejected", "in_progress", "implemented", "verified"];
export const REQUIREMENT_STATUS = ["not_assessed", "evidence_missing", "in_progress", "evidence_available", "pending_human_review", "org_confirmed", "not_applicable"];
export const ROADMAP_SCENARIOS = ["optimistic", "expected", "conservative"];
export const REPORT_STATUS = ["draft", "in_review", "approved", "exported"];
export const RATIONALISATION_STATUS = ["candidate", "verified", "rejected", "actioned"];
export const PROJECT_STATUS = ["candidate", "selected", "approved", "in_progress", "done"];
export const CRITICALITY = ["critical", "high", "medium", "low", "unknown"];
export const REL_TYPES = ["DEPENDS_ON", "DEPLOYED_ON", "COMMUNICATES_WITH", "ACCESSES", "CONTAINS", "SUPPORTS", "OWNED_BY", "PROTECTED_BY", "AFFECTED_BY", "REPLACES", "BLOCKS", "REQUIRES", "SHARES_CAPABILITY_WITH"];
export const PROVENANCE = ["observed", "inferred", "confirmed"];

export const EVIDENCE_TARGETS = ["asset", "risk", "finding", "classification", "treatment", "capability", "process", "control_assessment", "requirement"];
export const DOC_TYPES = ["business", "architecture", "system_description", "business_continuity", "risk_policy", "maintenance_record", "technology_strategy", "application_inventory", "operational", "other"];
