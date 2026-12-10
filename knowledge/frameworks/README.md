# Policy frameworks (machine-readable)

One JSON file per framework version, loaded idempotently into `policy_frameworks / policy_versions / policy_requirements`
by `python -m app.engines.policy.loader` (also run lazily on first `/api/v1/policies` call).

Shape: `{framework:{key,name,jurisdiction,authority}, version:{version,issued_on,source_urls,source_document_sha256,verification_notes[]}, requirements:[{key,parent_key,obligation_type,text,authoritative_source,source_section,applicability,required_evidence[],assessment_method,deadline,associated_controls,responsible_role,review_requirement}]}`

Rules: encode ONLY requirements actually stated in the cited official source, quoting the source text. `obligation_type`
is `mandatory` (must) or `recommendation` (should). `required_evidence` entries are product-defined evidence expectations.
