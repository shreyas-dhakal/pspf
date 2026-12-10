"""Deterministic advisory options. No guesses about costs, timing or risk scores."""
RULES = {
    "patch": ("Apply a verified fix", "An active finding has an asset-specific fixed version",
              "Validate update compatibility and test in staging",
              "Rescan the affected deployment and run service health checks", "Restore the tested pre-update release"),
    "upgrade": ("Upgrade to a supported release", "A supported migration path is documented",
                "Validate the migration path, compatibility and maintenance window",
                "Verify the deployed release, vendor support and application health", "Restore the previous deployment"),
    "replace": ("Replace the technology", "Evidence identifies a validated replacement path",
                "Map dependencies, migrate data and plan cutover",
                "Verify equivalent service and removal of the replaced instance", "Retain the prior service until acceptance"),
    "retire": ("Retire the technology", "Evidence records retirement readiness and no mapped blocking dependency",
               "Confirm usage, records retention and dependency coverage with owners",
               "Verify shutdown and removal from the active inventory", "Preserve tested restoration and retained data"),
    "consolidate": ("Consolidate into a verified alternative", "Evidence records a validated consolidation path",
                    "Confirm capability equivalence, capacity and dependent migrations",
                    "Verify required capabilities and removal of the redundant instance", "Preserve the original service through cutover"),
    "isolate": ("Review isolation for the exposed asset", "Inventory records public exposure",
                "Approve necessary routes and validate dependent service reachability",
                "Verify prohibited routes are blocked and required paths still work", "Restore approved connectivity if critical flows fail"),
    "restrict_access": ("Review and restrict access", "The asset has a known reachable exposure boundary",
                        "Identify authorised users, routes and service identities",
                        "Test authorised and unauthorised access", "Restore approved access via documented exception"),
    "improve_monitoring": ("Improve monitoring for the identified finding", "A verified vulnerability match supports targeted detection",
                           "Confirm telemetry availability and alert ownership",
                           "Demonstrate alert delivery, escalation and triage", "Revert disruptive collection settings"),
    "extended_support": ("Evaluate extended security support", "Evidence documents a currently available support offering",
                         "Confirm entitlement, coverage dates and security update terms",
                         "Verify contractual coverage and delivery of applicable fixes", "Escalate uncovered risks to governance"),
    "compensating": ("Evaluate the documented compensating control", "Evidence identifies an applicable compensating control",
                     "Confirm effectiveness criteria and operational ownership",
                     "Collect a repeatable test of control effectiveness", "Restore previous control configuration if needed"),
    "accept": ("Request time-bound risk acceptance", "An identified risk can be submitted to authorised governance",
               "Document residual risk, authority, review date and acceptance conditions",
               "Record the approval and monitor expiry and agreed conditions", "Reopen the decision when conditions change"),
}

FLAG_RULES = {
    "supported_upgrade_validated": "upgrade", "replacement_validated": "replace",
    "retirement_validated": "retire", "consolidation_validated": "consolidate",
    "extended_support_available": "extended_support", "compensating_control_applicable": "compensating",
}
PERMANENT = ("patch", "upgrade", "replace", "retire", "consolidate")
INTERIM = ("isolate", "restrict_access", "improve_monitoring", "extended_support", "compensating")
PRIORITY = (*PERMANENT, *INTERIM, "accept")


def applicable_options(*, lifecycle_state, exposed, fixed_versions, evidence_flags, has_dependents=False):
    kinds = {"accept"}
    if fixed_versions:
        # A scanner-reported fixed version is evidence a patch exists; withhold it only when the
        # product is verifiably out of all support (unknown lifecycle must not hide a documented fix).
        if lifecycle_state not in {"eol", "end_all_verified_support"}:
            kinds.add("patch")
        kinds.add("improve_monitoring")
    if exposed in {"public", "internal"}:
        kinds.add("restrict_access")
    if exposed == "public":
        kinds.add("isolate")
    kinds.update(kind for flag, kind in FLAG_RULES.items() if flag in evidence_flags)
    if has_dependents:
        kinds.discard("retire")
    return kinds
