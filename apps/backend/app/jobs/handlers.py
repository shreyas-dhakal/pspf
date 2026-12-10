"""Import every module that registers job handlers via @register(kind).
Each feature agent appends ONE import line for its own module here (merge conflicts are trivial)."""
# discovery agent:   from app.engines.normalisation import jobs as _norm  # noqa: F401
# risk/policy agent: from app.engines.risk_assessment import jobs as _risk  # noqa: F401
# planning agent:    from app.engines.optimisation import jobs as _opt  # noqa: F401
