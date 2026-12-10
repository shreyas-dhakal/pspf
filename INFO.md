# MASTER BUILD PROMPT — LEGACY TECHNOLOGY RISK INTELLIGENCE PLATFORM

## 1. Your role and execution instructions

You are the principal software architect, lead engineer and orchestration agent responsible for building a complete, functional legacy technology risk intelligence platform from scratch.

You have access to Orca Agent Orchestrator, Codex and Claude coding agents.

Use Orca to parallelise implementation across a maximum of four concurrent coding sessions. Create isolated Git worktrees and feature branches for each session. Coordinate dependencies, shared interfaces, database schemas and integration between agents.

You are responsible for architectural consistency, resolving merge conflicts, reviewing implementations, integrating all modules and ensuring the entire application runs successfully.

Do not stop after generating an architecture, implementation plan or project skeleton. Implement the complete software.

Make reasonable engineering decisions independently. Do not ask me to choose between libraries or architectural alternatives unless absolutely necessary.

Use real open-source tools, real data sources and actual API integrations. Do not create mocked scanners, simulated vulnerability findings, hardcoded assessment results or placeholder implementations.

I will provide the OpenAI API key through the environment configuration.

## 2. Product objective

Build a self-hostable, AI-powered Legacy Technology Risk Intelligence Platform that enables organisations to:

1. Discover and inventory their technology estate.
2. Identify unsupported and legacy technology.
3. Identify and assess cybersecurity risks.
4. Understand technology dependencies and business impact.
5. Develop evidence-backed legacy technology risk management plans.
6. Generate risk mitigation recommendations.
7. Establish measurable legacy technology reduction targets.
8. Generate prioritised remediation and modernisation roadmaps.
9. Discover technology estate rationalisation opportunities.
10. Generate regulatory assessment and compliance documentation.
11. Continuously monitor changes in technology risk.

This is not merely a vulnerability scanner, asset management dashboard or LLM wrapper.

The central value proposition is transforming fragmented technology information into actionable, evidence-backed risk management and modernisation decisions.

Build this as an independent application, without assuming any existing codebase or proprietary infrastructure.

## 3. Regulatory foundation

The initial regulatory framework supported by the product is Australian Government PSPF Direction 002-2026 — Strengthening Commonwealth Cyber Posture Against AI-Enabled Risks, issued on 29 September 2026.

Official sources:

- https://www.protectivesecurity.gov.au/publications-library/direction-002-2026-strengthening-commonwealth-cyber-posture-against-ai-enabled-risks
- https://www.protectivesecurity.gov.au/system/files/2026-09/pspf-direction-002-2026\_0.pdf
- https://www.protectivesecurity.gov.au/pspf-annual-release
- https://www.cyber.gov.au/publication/managing-the-risks-of-legacy-it-practitioner-guidance
- https://www.cyber.gov.au/publication/managing-the-risks-of-legacy-it-executive-guidance
- https://www.cyber.gov.au/ism
- https://www.cyber.gov.au/essentials/publication/assessment-evidence-guide-for-enterprise-it

Retrieve and review the official documents before implementing the policy engine. Use the current authoritative documents as the source of truth where they differ from this specification.

The direction establishes obligations relating to:

- Legacy technology stocktake.
- Identification of systems managed directly or on behalf of government entities.
- Prioritisation of public-facing technology.
- Development and maintenance of a legacy technology risk management plan.
- Establishment of legacy technology reduction targets aligned with organisational risk tolerance.
- Development of prioritisation strategies.
- Risk mitigations for legacy technology that must remain operational.
- Procedures for identifying technology estate rationalisation opportunities.
- Reporting to Home Affairs.
- Additional requirements for Systems of Government Significance.

The general deadline is 31 March 2027. Earlier requirements apply to Systems of Government Significance, with a deadline of 31 December 2026.

Do not invent the contents of unavailable explanatory notes or assume additional requirements that cannot be verified.

The platform must distinguish between:

- Mandatory regulatory requirements.
- Official cybersecurity recommendations.
- Organisation-specific policies.
- Product-generated recommendations.
- Verified evidence.
- Unverified assumptions.

Do not represent the product as government-approved, accredited or capable of automatically certifying compliance.

Design a versioned policy framework architecture so that additional regulations and organisational policies can be added without modifying the core discovery and risk engines.

## 4. Mandatory technology stack

### Frontend

- Next.js with TypeScript and App Router.
- shadcn/ui for the component system.
- Tailwind CSS.
- TanStack Table.
- TanStack Query.
- React Hook Form and Zod.
- Recharts for charts.
- React Flow or Cytoscape.js for interactive dependency graphs.
- Lucide icons.

Use genuine shadcn/ui components rather than recreating primitive UI components unnecessarily.

### Backend

- Python 3.12 or a compatible supported version.
- FastAPI.
- Pydantic.
- SQLAlchemy.
- Alembic.
- PostgreSQL.
- pgvector.
- NetworkX.
- Redis.
- Celery.
- Google OR-Tools.
- OpenAI Python SDK.
- HTTPX.
- Tenacity.
- Structured logging.

### Infrastructure

- Docker Compose.
- Separate frontend, backend, worker, database and Redis services.
- Persistent volumes.
- Environment-based configuration.
- Health checks.
- Secure local file storage abstraction.
- Reproducible dependency lockfiles.

Prefer a modular monolith over unnecessary microservices.

### Open-source discovery and security tools

Integrate the following actual tools:

Syft:
https://github.com/anchore/syft

Grype:
https://github.com/anchore/grype

Trivy:
https://github.com/aquasecurity/trivy

osquery:
https://github.com/osquery/osquery

OSV:
https://github.com/google/osv.dev

endoflife.date:
https://github.com/endoflife-date/endoflife.date

Package URL:
https://github.com/package-url/purl-spec

CycloneDX:
https://github.com/CycloneDX/specification

Tree-sitter:
https://github.com/tree-sitter/tree-sitter

NetworkX:
https://github.com/networkx/networkx

Google OR-Tools:
https://github.com/google/or-tools

Optional code understanding adapter:

https://github.com/Graphify-Labs/graphify

Use CISA KEV, FIRST EPSS, NVD and vendor security advisories as additional vulnerability intelligence sources.

Review upstream documentation and licensing before selecting implementation versions.

Use Syft and Grype as the primary software inventory and vulnerability discovery pipeline. Use Trivy for complementary container and configuration analysis. Avoid unnecessarily duplicating scanner functionality.

## 5. Repository structure

Create the following logical repository structure:

\`\`\`text
legacy-intelligence/
├── apps/
│   ├── frontend/
│   └── backend/
├── collectors/
│   ├── syft/
│   ├── grype/
│   ├── trivy/
│   ├── osquery/
│   └── inventory\_import/
├── engines/
│   ├── normalisation/
│   ├── lifecycle/
│   ├── vulnerability/
│   ├── legacy\_classification/
│   ├── dependency\_graph/
│   ├── business\_context/
│   ├── risk\_assessment/
│   ├── policy/
│   ├── treatment/
│   ├── rationalisation/
│   ├── optimisation/
│   └── reporting/
├── workers/
├── knowledge/
│   ├── frameworks/
│   ├── vendor\_guidance/
│   └── control\_catalogues/
├── infrastructure/
├── scripts/
├── docs/
├── docker-compose.yml
├── .env.example
├── Makefile
└── README.md
\`\`\`

Adjust physical packaging where necessary to ensure Python imports, Docker builds and development workflows remain straightforward.

## 6. Shared data model

Implement a comprehensive relational database schema.

Core entities:

- Organisations.
- Users.
- Organisation memberships.
- Assessment scopes.
- Data sources.
- Import jobs.
- Scan jobs.
- Scan snapshots.
- Assets.
- Applications.
- Hosts.
- Software components.
- Technology products.
- Technology versions.
- Asset relationships.
- Lifecycle records.
- Vendor support records.
- Vulnerability records.
- Vulnerability findings.
- Business capabilities.
- Business processes.
- Business owners.
- Security controls.
- Control assessments.
- Legacy classifications.
- Risk assessments.
- Risk scenarios.
- Treatment options.
- Treatment actions.
- Remediation projects.
- Reduction targets.
- Roadmaps.
- Roadmap milestones.
- Rationalisation candidates.
- Policy frameworks.
- Policy versions.
- Policy requirements.
- Requirement assessments.
- Evidence records.
- Reports.
- Approval records.
- Audit events.

Every organisation-owned record must be scoped to its organisation.

Use UUID identifiers, appropriate foreign keys, indexes, timestamps and explicit status fields.

Preserve historical assessments instead of destructively overwriting previous results.

### Evidence architecture

Evidence is a first-class entity.

Every finding, classification, risk assessment and recommendation must be linked to supporting evidence wherever available.

Each evidence record must contain:

- Source type.
- Source identifier.
- Source location.
- Collection timestamp.
- Relevant content or structured observation.
- Content hash.
- Collector or model responsible.
- Associated assets.
- Evidence quality.
- Verification status.
- Source version.
- Relevant file paths, document references or advisory identifiers.

Store model-generated inferences separately from directly observed facts.

Unknown values must remain unknown. Missing evidence must not be treated as evidence of safety.

## 7. Module A — Technology discovery and inventory

Build a genuine inventory discovery engine.

### Supported ingestion methods

Implement:

- CSV and JSON inventory uploads.
- Repository ZIP uploads.
- Authorised Git repository imports.
- CycloneDX SBOM imports.
- SPDX SBOM imports.
- Docker image scanning.
- osquery inventory result imports.
- Manual asset registration.
- Business document uploads.
- Infrastructure inventory uploads.

Provide downloadable CSV templates and schemas.

For uploaded source repositories:

1. Validate the archive.
2. Extract it into an isolated temporary environment.
3. Execute Syft.
4. Collect dependency and package information.
5. Identify languages, frameworks and runtime configuration.
6. Inspect relevant manifests, lockfiles and configuration files.
7. Identify declared services and infrastructure dependencies.
8. Persist the resulting inventory.
9. Delete temporary files according to retention settings.

Do not execute arbitrary source code, dependency installation scripts or application startup commands from uploaded repositories.

For endpoint discovery, provide a documented osquery collection workflow that collects authorised host inventory and imports the resulting structured output.

Collect:

- Host identifiers.
- Operating systems.
- OS versions.
- Installed packages.
- Running services.
- Hardware metadata where available.
- Network interfaces.
- Listening services.
- Installed application information.

Do not claim remote discovery has occurred unless actual collection data exists.

### Asset categorisation

Support:

- Applications.
- Operating systems.
- Runtimes.
- Frameworks.
- Libraries.
- Databases.
- Containers.
- Servers.
- Virtual machines.
- Network equipment.
- Communication protocols.
- Cloud services.
- Third-party systems.
- Hardware.
- Custom and proprietary technology.

Not every category will have the same discovery coverage. Explicitly report unsupported or unassessed asset types.

### Normalisation

Create a canonical asset and component identity layer using:

- Package URLs.
- CPE identifiers where appropriate.
- Ecosystem-specific version semantics.
- Vendor and product identifiers.
- Deployment identifiers.
- Source identifiers.
- Host and application relationships.

Deduplicate repeated observations without accidentally merging separate deployed instances.

Distinguish between a dependency declared in source code and a dependency verified as deployed in production.

### Inventory outputs

Provide:

- Complete technology inventory.
- Asset discovery coverage.
- Software component inventory.
- Application inventory.
- Host inventory.
- Unknown assets.
- Unsupported asset categories.
- Unverified observations.
- Evidence references.
- Historical inventory differences.

## 8. Module B — Lifecycle intelligence engine

Build an engine that resolves technology products and versions to their vendor support lifecycle.

Integrate the actual endoflife.date API.

Implement:

- Product alias normalisation.
- Version cycle resolution.
- Version range matching.
- Vendor mapping.
- Lifecycle data caching.
- Automatic refresh.
- Support contract records.
- Manual vendor evidence overrides.
- Lifecycle source conflict handling.
- Lifecycle history.

Use vendor lifecycle documentation as authoritative evidence when available.

Support the following lifecycle states:

- Supported.
- Approaching end of support.
- End of standard support.
- Extended support.
- End of all verified support.
- End of life.
- Unknown.
- Conflicting evidence.
- Custom support arrangement.

Do not assume that a product is unsupported merely because a newer version exists.

Do not assume an organisation has purchased extended support unless evidence exists.

Display:

- Standard support end date.
- Extended support end date.
- Latest known release.
- Installed version.
- Verified organisational support entitlement.
- Support provider.
- Source.
- Last verification timestamp.

Provide upcoming lifecycle deadlines and historical trends.

## 9. Module C — Legacy classification engine

Implement the legacy technology definition from the applicable PSPF release and Direction 002-2026.

Verify the exact definition against official policy documents.

The classification must evaluate both technology support status and organisational impact.

Organisational impact factors include:

- Maintenance feasibility.
- Availability of technical expertise.
- Economic viability.
- Acceptable risk levels.
- Business utility.
- Alignment with technology strategy.

Represent each classification criterion using three-valued logic:

- True.
- False.
- Unknown.

Generate separate classification states:

- Confirmed legacy technology.
- Potential legacy technology requiring review.
- Does not meet verified legacy criteria.
- Insufficient information.
- Conflicting evidence.

Use deterministic rules to evaluate regulatory definitions.

Use the LLM only to extract relevant organisational context from evidence and propose interpretations.

The LLM must not independently declare an asset compliant, non-compliant or legacy without sufficient supporting evidence.

Provide a classification explanation showing exactly which criteria were satisfied and which information is missing.

## 10. Module D — Vulnerability intelligence engine

Implement genuine vulnerability discovery using Grype, Trivy and imported SBOM data.

Integrate:

- OSV.
- CISA Known Exploited Vulnerabilities catalogue.
- FIRST EPSS.
- NVD where appropriate.
- Vendor advisories.

Implement background synchronisation jobs with caching, retry logic and source freshness tracking.

For every vulnerability finding, collect:

- Vulnerability identifiers and aliases.
- Affected asset and component.
- Installed version.
- Affected version range.
- CVSS score and vector where available.
- Known exploitation status.
- EPSS score where applicable.
- Fix availability.
- Fixed versions.
- Advisory source.
- Publication date.
- Last modification date.
- Evidence.
- Matching confidence.
- Finding status.

Deduplicate vulnerability aliases across databases.

Use ecosystem-aware package matching.

Account for distribution-specific package versions and security backports where evidence supports them.

Do not treat version-only matching as definitive proof of exploitability.

Support finding states:

- Open.
- Under review.
- Mitigated.
- Resolved.
- Not affected with evidence.
- Risk accepted.
- Unknown.

Create persistent scan snapshots and identify newly introduced, resolved and changed findings.

## 11. Module E — Technology dependency graph

Build a heterogeneous dependency graph using PostgreSQL relationship records and NetworkX.

Node types:

- Applications.
- Hosts.
- Services.
- Components.
- Runtimes.
- Databases.
- Network zones.
- Business processes.
- Business capabilities.
- Vulnerabilities.
- Security controls.
- Owners.
- Remediation projects.

Relationship types:

- DEPENDS\_ON.
- DEPLOYED\_ON.
- COMMUNICATES\_WITH.
- ACCESSES.
- CONTAINS.
- SUPPORTS.
- OWNED\_BY.
- PROTECTED\_BY.
- AFFECTED\_BY.
- REPLACES.
- BLOCKS.
- REQUIRES.
- SHARES\_CAPABILITY\_WITH.

Construct relationships from:

- Software manifests.
- Container configurations.
- Infrastructure configuration.
- Imported architecture information.
- Code analysis.
- Business documentation.
- Manually confirmed relationships.

Use Tree-sitter where applicable for static code analysis.

Provide an optional adapter for Graphify graph outputs if its available interfaces are suitable.

Clearly distinguish observed, inferred and manually confirmed relationships.

Implement graph algorithms for:

- Upstream and downstream dependency traversal.
- Transitive impact analysis.
- Strongly connected components.
- Dependency cycle detection.
- Shared dependency discovery.
- Critical dependency identification.
- Blast radius estimation.
- Remediation prerequisite ordering.

Render an interactive graph explorer in the frontend.

Allow users to select an asset or vulnerability and see potentially affected systems and business processes.

Do not invent runtime relationships solely from static source code.

## 12. Module F — Business context intelligence

Build an organisation-specific business context engine.

Accept:

- Business documents.
- Architecture documents.
- System descriptions.
- Business continuity plans.
- Risk policies.
- Maintenance records.
- Technology strategies.
- Application inventories.
- Operational documentation.
- Manually provided business context.

Use document parsing, chunking, embeddings and structured LLM extraction.

Store and retrieve document evidence using PostgreSQL and pgvector.

Extract:

- Business capabilities.
- Business processes.
- Application responsibilities.
- Data sensitivity.
- Business criticality.
- System owners.
- Maintenance constraints.
- Business continuity requirements.
- Recovery requirements.
- Organisational risk tolerance.
- Technology strategy constraints.
- Regulatory obligations.
- Known operational dependencies.

Every extracted item must contain supporting document references.

Use an evidence-backed mapping workflow to associate business processes with technology assets.

Provide a review interface where users can confirm, reject or modify inferred relationships.

Implement a missing-information engine that identifies the most important questions requiring human input.

Examples of missing information include unknown business ownership, unverified external exposure, missing support contracts and unknown recovery requirements.

Prioritise questions that materially affect risk classification or remediation decisions.

## 13. Module G — Contextual cybersecurity risk assessment

Build a proper contextual risk assessment engine.

Do not use a single arbitrary LLM-generated risk score.

Maintain separate dimensions for:

- Technical vulnerability severity.
- Exploitation likelihood.
- External exposure.
- Technology lifecycle status.
- Business criticality.
- Data sensitivity.
- Operational dependencies.
- Existing security controls.
- Evidence confidence.

Generate risk scenarios rather than merely duplicating vulnerability findings.

Each risk scenario must identify:

- Affected technology.
- Threat event.
- Exposure or weakness.
- Potential organisational consequences.
- Supporting vulnerability findings.
- Affected business capabilities.
- Existing security controls.
- Inherent risk.
- Residual risk.
- Evidence quality.
- Accountable owner.
- Recommended treatment.

Implement a configurable likelihood-impact risk matrix.

Use an ordinal likelihood scale of 1–5 and impact scale of 1–5 as the initial configurable assessment method.

Provide distinct labels and definitions for each level.

Allow organisations to configure:

- Risk appetite.
- Risk thresholds.
- Risk escalation rules.
- Mandatory treatment conditions.
- Critical business processes.
- Risk acceptance authority.

Use explicit escalation rules for confirmed known-exploited vulnerabilities on exposed critical systems.

Do not automatically lower risk because a security control is claimed to exist.

Only reduce assessed residual risk when the relevant control's effectiveness is sufficiently evidenced.

Unknown exposure, business criticality or control effectiveness must be visible as uncertainty.

Allow risk scores and estimates to be recalculated when evidence changes.

Provide a complete explanation of the factors that contributed to each assessment.

## 14. Module H — Regulatory policy engine

Build a machine-readable, versioned policy framework engine.

Represent policy requirements as structured data containing:

- Framework identifier.
- Framework version.
- Requirement identifier.
- Requirement text or appropriately attributed summary.
- Authoritative source.
- Applicability conditions.
- Required evidence.
- Assessment method.
- Relevant deadlines.
- Associated controls.
- Responsible owner.
- Review requirements.

Implement PSPF Direction 002-2026 as the initial policy pack.

Map official requirements to actual software capabilities.

For each requirement, support:

- Not assessed.
- Evidence missing.
- In progress.
- Evidence available.
- Pending human review.
- Organisation-confirmed completion.
- Not applicable with justification.

Create a distinction between collecting evidence, completing an activity and verifying regulatory conformity.

Support requirement-specific evidence collection.

Examples:

- Stocktake completion requires documented scope and inventory.
- Risk management planning requires a maintained plan and accountable ownership.
- Reduction targets require an approved measurable baseline and objective.
- Prioritisation requires a documented decision methodology.
- Mitigations require documented proposed or implemented controls.
- Rationalisation requires documented assessment procedures and opportunities.

For Systems of Government Significance, only implement verified requirements. Support importing additional official guidance when supplied by an authorised user.

Build a policy coverage dashboard.

Do not present an invented aggregate percentage as a definitive compliance score.

## 15. Module I — AI-powered risk treatment and management planning

Build an evidence-backed recommendation engine.

Use:

- Deterministic risk treatment rules.
- Official government guidance.
- Vendor advisories.
- Vendor migration documentation.
- Organisation-specific constraints.
- Dependency graph analysis.
- OpenAI structured outputs.

For each identified risk, generate relevant treatment options:

- Patch.
- Upgrade.
- Replace.
- Retire.
- Consolidate.
- Isolate.
- Restrict access.
- Improve monitoring.
- Obtain extended security support.
- Apply compensating controls.
- Accept risk through authorised governance.

Do not recommend actions unsupported by the available technology and evidence.

For every treatment option, generate:

- Description.
- Associated risk.
- Affected assets.
- Justification.
- Supporting evidence.
- Applicable regulatory guidance.
- Required prerequisites.
- Implementation considerations.
- Potential business impact.
- Estimated effort range.
- Estimated cost range where sufficient inputs exist.
- Expected risk reduction.
- Estimated remaining risk.
- Verification requirements.
- Rollback considerations.
- Required approval.
- Recommended owner.
- Proposed timeline.

Where estimates cannot be justified, mark them as unavailable and request inputs.

Compare competing treatment options.

Generate a recommended treatment strategy with clear reasoning and alternatives.

When replacement cannot happen immediately, generate an interim risk mitigation plan.

Recommendations must remain advisory. Do not autonomously modify customer infrastructure, apply firewall rules or patch production systems.

### Risk management plan generator

Generate a complete, editable legacy technology risk management plan containing:

- Executive summary.
- Assessment scope.
- Inventory methodology.
- Legacy technology findings.
- Risk methodology.
- Risk register.
- Risk appetite.
- Prioritisation strategy.
- Treatment options.
- Recommended mitigations.
- Reduction targets.
- Remediation roadmap.
- Rationalisation strategy.
- Responsible owners.
- Review schedule.
- Evidence references.
- Outstanding decisions.
- Approval records.

Support revision history and approval workflows.

## 16. Module J — Technology estate rationalisation

Build an engine for identifying technology consolidation, retirement and replacement opportunities.

Analyse:

- Applications with overlapping business capabilities.
- Repeated technology stacks.
- Duplicate services.
- Redundant software products.
- Shared databases.
- Applications with declining business utility.
- Systems with high maintenance costs.
- Unsupported technologies used across multiple applications.
- Dependencies preventing retirement.

Implement a candidate-generation pipeline using:

1. Structured business capability matching.
2. Semantic similarity between application descriptions.
3. Dependency graph analysis.
4. Technology stack comparison.
5. Operational usage evidence where available.
6. Maintenance and cost information.
7. Human verification.

Use vector similarity only to identify candidates, not to conclusively declare two applications functionally equivalent.

For every rationalisation candidate, provide:

- Affected applications.
- Potential overlap.
- Supporting evidence.
- Potentially unique business capabilities.
- Consolidation or retirement options.
- Dependencies.
- Possible operational impact.
- Required additional information.
- Proposed next steps.

Never recommend immediate decommissioning solely because two application descriptions appear similar.

Provide an interactive rationalisation workspace.

## 17. Module K — Legacy reduction target and optimisation engine

Build a mathematical optimisation engine using Google OR-Tools.

The objective is to maximise achievable risk reduction and legacy technology reduction under organisational constraints.

Create measurable baseline indicators:

- Total discovered assets.
- Total assessed assets.
- Confirmed legacy assets.
- Potential legacy assets.
- Unsupported technology instances.
- Public-facing legacy assets.
- Critical legacy assets.
- Unresolved high-priority risks.
- Legacy technology exposure by category.

Use a stable counting methodology and baseline snapshots to prevent misleading progress metrics.

Define candidate remediation projects with:

- Associated assets.
- Associated risks.
- Estimated implementation cost.
- Engineering effort.
- Estimated duration.
- Expected risk reduction.
- Expected legacy asset reduction.
- Dependencies.
- Required teams.
- Required approvals.
- Mandatory deadlines.
- Mutually exclusive alternatives.
- Operational constraints.

Use binary decision variables to select remediation projects.

Maximise total incremental risk reduction and configurable legacy reduction objectives.

Support constraints for:

- Available budget.
- Engineering capacity.
- Project dependencies.
- Required treatment deadlines.
- Mutually exclusive actions.
- Maximum concurrent projects.
- Maintenance windows.
- Mandatory remediation actions.
- Shared dependencies.

Prevent double-counting of assets and risk reductions when projects overlap.

Implement project scheduling using appropriate OR-Tools scheduling capabilities.

Use lower, expected and upper effort estimates where sufficient data exists.

Generate optimistic, expected and conservative planning scenarios.

Clearly distinguish risk mitigation from actual legacy technology elimination. Isolation may reduce risk without reducing the legacy asset count.

### Target generation

Generate proposed targets such as:

- Reduce unsupported public-facing technology.
- Reduce critical legacy technology.
- Reduce overall legacy asset count.
- Reduce unresolved unacceptable risk.
- Replace shared unsupported dependencies.
- Consolidate redundant technology.

Do not hardcode government-mandated reduction percentages that do not exist.

Allow users to set their own organisational targets and determine feasibility.

Generate:

- Proposed targets.
- Prioritised project portfolio.
- Estimated cost and resource usage.
- Project schedule.
- Dependencies.
- Milestones.
- Expected risk reduction.
- Expected legacy technology reduction.
- Unresolved constraints.
- Alternative scenarios.

Provide interactive budget, engineering capacity and planning horizon controls in the frontend.

Recalculate plans using the actual optimisation engine, not an LLM-generated schedule.

## 18. Module L — Continuous monitoring

Implement recurring monitoring jobs for:

- New vulnerability advisories.
- Updated exploitation intelligence.
- Technology lifecycle changes.
- Newly unsupported technologies.
- Asset inventory changes.
- New software versions.
- Changed dependencies.
- Expiring risk acceptance decisions.
- Outstanding remediation deadlines.
- Reduction target progress.
- Stale evidence.
- Missing assessment information.

Implement event-driven reassessment.

When an underlying observation changes:

1. Identify affected assets.
2. Recalculate relevant legacy classifications.
3. Reassess affected risks.
4. Identify invalidated recommendations.
5. Flag potentially outdated risk management plans.
6. Notify relevant users.
7. Preserve historical assessment records.

Provide notification preferences and in-app notifications.

Do not implement automatic external submissions to government authorities.

## 19. Module M — Reporting and evidence exports

Implement real report generation using Jinja2 and WeasyPrint or an appropriate maintained open-source reporting library.

Provide PDF, CSV and structured JSON exports where applicable.

Reports must include:

1. Legacy technology stocktake.
2. Technology inventory.
3. Cybersecurity risk register.
4. Legacy technology risk management plan.
5. Risk mitigation strategy.
6. Legacy technology reduction targets.
7. Prioritised remediation roadmap.
8. Technology rationalisation assessment.
9. Regulatory requirement evidence matrix.
10. Executive risk summary.
11. Historical risk and reduction progress.
12. Assessment scope and coverage report.

Every generated report must include:

- Organisation.
- Assessment scope.
- Generation date.
- Data freshness.
- Policy framework version.
- Evidence references.
- Assessment status.
- Approval status.
- Relevant assumptions and unknowns.

Provide document versioning.

Allow users to edit and approve generated plans before exporting final reports.

## 20. Frontend requirements

Build a polished, professional enterprise application using shadcn/ui.

Use a consistent design system with:

- Clean typography.
- Neutral colour palette.
- Restrained use of semantic risk colours.
- Responsive layouts.
- Light and dark modes.
- Accessible interactions.
- Meaningful loading states.
- Proper error handling.
- Empty states that guide users toward actual actions.
- Subtle transitions.
- Consistent spacing and hierarchy.

Avoid excessive gradients, decorative cards, oversized headings and generic AI dashboard aesthetics.

Use real backend data throughout.

### Navigation

Implement the following application routes:

- Overview.
- Technology Inventory.
- Applications.
- Infrastructure.
- Legacy Technology.
- Vulnerabilities.
- Dependency Explorer.
- Business Context.
- Risk Register.
- Security Controls.
- Treatment Plans.
- Rationalisation.
- Reduction Targets.
- Modernisation Roadmap.
- Regulatory Frameworks.
- Compliance Evidence.
- Reports.
- Activity.
- Integrations.
- Settings.

### Overview dashboard

Display:

- Discovered technology assets.
- Assessment coverage.
- Confirmed legacy assets.
- Potential legacy assets.
- Unsupported technology.
- Public-facing legacy assets.
- Critical cybersecurity risks.
- Upcoming support deadlines.
- Risk trends.
- Reduction target progress.
- Regulatory requirement assessment status.
- Recent inventory changes.
- Highest-priority recommended actions.

Every visualisation must use real persisted data.

### Asset detail page

Include tabs for:

- Overview.
- Components.
- Lifecycle.
- Vulnerabilities.
- Dependencies.
- Business context.
- Risk assessments.
- Treatment options.
- Evidence.
- History.

### Risk register

Use an advanced data table with:

- Filtering.
- Sorting.
- Search.
- Pagination.
- Column visibility.
- Bulk review actions.
- Risk ownership.
- Review status.
- Evidence indicators.
- Export.

### Dependency explorer

Create an interactive dependency graph.

Support:

- Node selection.
- Expand and collapse.
- Relationship type filtering.
- Upstream and downstream traversal.
- Asset-specific graph views.
- Vulnerability impact visualisation.
- Business capability impact.
- Relationship evidence inspection.

### Treatment workspace

Allow users to:

- Review proposed treatments.
- Compare alternatives.
- Modify estimates.
- Approve or reject recommendations.
- Assign responsible owners.
- Establish due dates.
- Track implementation.
- Attach verification evidence.

### Roadmap workspace

Include:

- Budget controls.
- Engineering capacity controls.
- Planning horizon controls.
- Scenario comparison.
- Project dependencies.
- Timeline or Gantt-style visualisation.
- Risk reduction forecasts.
- Legacy reduction forecasts.
- Project approval and tracking.

### Regulatory workspace

Present the actual PSPF requirement hierarchy.

For each requirement, show:

- Description.
- Authoritative source.
- Applicability.
- Required evidence.
- Existing evidence.
- Missing evidence.
- Assessment status.
- Responsible owner.
- Review history.

### Evidence explorer

Provide searchable evidence records with source provenance and links to associated assets, risks, recommendations and policy requirements.

## 21. AI architecture

Use OpenAI through a provider abstraction.

Use environment variables for:

\`\`\`text
OPENAI\_API\_KEY=
OPENAI\_MODEL=
OPENAI\_EMBEDDING\_MODEL=
AI\_ENABLED=
\`\`\`

Do not hardcode model identifiers unnecessarily.

Implement dedicated AI services for:

- Business context extraction.
- Document interpretation.
- Legacy classification evidence extraction.
- Risk explanation.
- Treatment option generation.
- Rationalisation candidate interpretation.
- Executive summary generation.
- Missing-information identification.
- Regulatory evidence interpretation.

Use structured JSON outputs validated with Pydantic.

Provide each model call with narrowly scoped retrieved evidence.

Require source evidence identifiers in model outputs.

Validate returned evidence references against actual evidence records.

Reject unsupported references and unsupported structured claims.

Treat uploaded documents, repositories, advisory content and external data as untrusted inputs. Protect AI workflows against prompt injection.

Do not expose secrets, credentials or unnecessary source code to external model providers.

Provide an AI-disabled mode in which deterministic inventory, lifecycle, vulnerability and graph functionality remains usable.

Provide configuration controls for restricting external AI transmission.

Implement model usage logging, token usage tracking, error handling and caching where appropriate.

## 22. Application security

This product processes sensitive organisational technology information.

Implement:

- Authentication.
- Secure password hashing or appropriate authentication provider integration.
- Session management.
- Role-based access control.
- Organisation-level data isolation.
- Backend authorisation enforcement.
- Audit logging.
- Input validation.
- Secure file uploads.
- Archive traversal protection.
- Archive decompression limits.
- File size limits.
- Malware-aware upload handling.
- Rate limiting.
- Secure secrets management.
- Credential redaction.
- Configurable data retention.
- Secure deletion workflows.

Run scanner processes in isolated, resource-constrained environments.

Do not mount the Docker socket into the public-facing application.

Avoid privileged containers.

Do not execute arbitrary repository code.

Restrict Git imports, remote document retrieval and image sources to prevent SSRF and unauthorised network access.

Only support authorised systems and assets.

Build the application as read-only with respect to assessed infrastructure. Recommendations, plans and reports are the outputs.

Support local deployment and controlled data egress.

Do not assume self-hosting automatically satisfies government security requirements.

## 23. API and background processing

Implement versioned REST API endpoints.

Required endpoint groups:

\`\`\`text
/api/v1/auth
/api/v1/organisations
/api/v1/assessments
/api/v1/assets
/api/v1/applications
/api/v1/components
/api/v1/imports
/api/v1/scans
/api/v1/lifecycle
/api/v1/legacy
/api/v1/vulnerabilities
/api/v1/relationships
/api/v1/graph
/api/v1/business-context
/api/v1/risks
/api/v1/controls
/api/v1/treatments
/api/v1/rationalisation
/api/v1/targets
/api/v1/roadmaps
/api/v1/policies
/api/v1/evidence
/api/v1/reports
/api/v1/notifications
/api/v1/jobs
/api/v1/settings
\`\`\`

Use background jobs for:

- File processing.
- Scanner execution.
- Vulnerability synchronisation.
- Lifecycle synchronisation.
- Document extraction.
- Embeddings.
- Graph construction.
- Risk reassessment.
- AI planning.
- Optimisation.
- Report generation.

Provide:

- Job status.
- Progress reporting.
- Cancellation where supported.
- Retry handling.
- Error messages.
- Idempotency.
- Job history.

Use polling or server-sent events for frontend job progress updates.

Do not block HTTP requests during long-running processing.

## 24. Orca orchestration and worktree allocation

Use a maximum of four concurrent coding agents.

You, the lead Claude agent, are responsible for coordination and final integration.

### Preparation stage — Lead Claude

Before parallel development:

1. Initialise the Git repository.
2. Create the monorepo foundation.
3. Define shared database models.
4. Define API contracts.
5. Establish shared domain types.
6. Define evidence interfaces.
7. Establish job-processing interfaces.
8. Define integration boundaries.
9. Create the root architecture documentation.
10. Initialise Docker Compose.
11. Create the worktrees and allocate tasks.

Commit the shared foundation before creating parallel worktrees.

### Agent 1 — Codex: Discovery and technology intelligence

Branch: \`feature/discovery-intelligence\`

Own:

- Inventory ingestion.
- Syft integration.
- Grype integration.
- Trivy integration.
- osquery import workflow.
- SBOM processing.
- Asset normalisation.
- Lifecycle intelligence.
- Legacy classification.
- Vulnerability intelligence.
- Discovery jobs and APIs.

Deliver actual working integrations and persisted results.

### Agent 2 — Claude or Codex: Risk and regulatory intelligence

Branch: \`feature/risk-policy-intelligence\`

Own:

- Evidence architecture implementation.
- Document ingestion.
- Business context extraction.
- Vector retrieval.
- Contextual risk assessment.
- Risk matrix.
- Security control records.
- PSPF policy engine.
- Regulatory evidence mapping.
- Risk register APIs.
- AI service abstraction.

Deliver traceable, evidence-backed risk assessment workflows.

### Agent 3 — Codex: Graph, treatment and optimisation

Branch: \`feature/planning-intelligence\`

Own:

- Dependency graph.
- Static analysis adapters.
- Graph algorithms.
- Impact analysis.
- Treatment rules.
- AI remediation planning.
- Rationalisation engine.
- Reduction target engine.
- OR-Tools optimisation.
- Roadmap generation.
- Report generation.

Deliver working planning workflows using real database records.

### Agent 4 — Claude or Codex: Frontend application

Branch: \`feature/frontend\`

Own:

- Next.js application.
- shadcn/ui setup.
- Design system.
- Layout and navigation.
- Authentication interfaces.
- Onboarding.
- Inventory workspace.
- Risk workspace.
- Dependency explorer.
- Treatment workspace.
- Regulatory workspace.
- Rationalisation workspace.
- Target and roadmap workspace.
- Reports.
- Integration settings.
- API client integration.
- Responsive design.

Use agreed API contracts.

Do not create fake backend responses to make screens appear functional.

Implement genuine empty, loading and error states until corresponding APIs return real data.

### Orchestration rules

- Each agent owns clearly defined files and modules.
- Agents must not modify another agent's owned modules without coordination.
- Shared schema changes require lead-agent approval.
- Use committed interfaces as contracts.
- Communicate dependency changes through Orca.
- Maintain an integration checklist.
- Use real Git commits throughout development.
- Merge backend foundations before dependent modules.
- Resolve conflicts deliberately.
- Do not discard another agent's implementation.
- Do not allow incompatible duplicate services or abstractions.
- Reuse common utilities rather than independently recreating them.
- After each merge, verify the integrated application builds.

If an agent completes its work early, assign it integration or code review tasks rather than allowing unrelated feature expansion.

## 25. Required end-to-end workflow

The final application must support this actual workflow:

1. A user creates an organisation.
2. The user creates an assessment scope.
3. The user uploads an asset inventory, repository or SBOM.
4. The application performs genuine technology discovery.
5. Discovered assets and components are persisted.
6. Lifecycle information is retrieved.
7. Vulnerability scanners identify actual findings.
8. Legacy classifications are generated.
9. The user uploads business documentation or provides organisational context.
10. Business capabilities and dependencies are extracted.
11. A technology dependency graph is constructed.
12. Contextual risk assessments are generated.
13. The user reviews missing evidence and confirms business context.
14. Risks are prioritised.
15. Treatment options are generated.
16. Rationalisation candidates are identified.
17. The user specifies budget, capacity and risk tolerance.
18. The optimisation engine generates proposed reduction targets.
19. A prioritised remediation roadmap is generated.
20. The PSPF policy engine maps assessment activities and evidence to relevant requirements.
21. The user reviews and approves the risk management plan.
22. The application generates downloadable regulatory assessment documents.
23. The application continues monitoring relevant lifecycle and vulnerability changes.

All these stages must communicate through the actual shared database and API.

No disconnected demonstration screens.

## 26. Implementation quality requirements

Prioritise functional software over elaborate architecture.

Do not:

- Create fake vulnerability findings.
- Create hardcoded organisations.
- Populate the application with fabricated inventory data.
- Generate arbitrary confidence scores.
- Invent policy requirements.
- Invent vendor support information.
- Invent business dependencies.
- Return fictional optimisation results.
- Use placeholder buttons that do nothing.
- Leave core workflows unimplemented.
- Claim unavailable data has been collected.
- Create unnecessary paid-service dependencies.
- Replace deterministic engineering with unrestricted LLM calls.

Implement unit and integration checks for critical logic, particularly legacy classification, asset normalisation, vulnerability matching, access control, risk calculations and optimisation constraints.

I will perform my own product and acceptance testing. Do not spend development time producing extensive synthetic customer scenarios or mock business applications.

Use live integrations and authorised local inputs for development verification wherever practical.

## 27. Final integration and delivery

The final product must be runnable locally through a documented setup process.

Provide:

- Complete source code.
- Docker Compose configuration.
- Database migrations.
- Environment configuration template.
- Dependency lockfiles.
- Scanner installation or container configuration.
- Initial policy pack.
- Background worker configuration.
- Lifecycle and vulnerability synchronisation commands.
- Local deployment instructions.
- Production deployment considerations.
- API documentation.
- Architecture documentation.
- Open-source attribution and licence information.
- Operational troubleshooting guide.

Provide convenient commands equivalent to:

\`\`\`bash
cp .env.example .env
docker compose up --build -d
\`\`\`

Include Makefile commands for:

\`\`\`text
make setup
make start
make stop
make migrate
make logs
make health
make sync-intelligence
\`\`\`

Ensure first-time database initialisation works.

Ensure all required infrastructure services communicate correctly.

Run database migrations, frontend type checking, backend checks and Docker builds.

Verify scanner binaries and vulnerability database initialisation.

Verify actual API connectivity where credentials are available.

Ensure authentication and organisation isolation work.

Review the complete workflow for disconnected modules.

Where credentials or customer inputs are required, provide the actual configuration interface and report that the corresponding live verification remains pending.

Do not declare a feature working if it has not been implemented.

## 28. Final instruction

Begin implementation immediately.

Use Orca to coordinate the coding agents and execute the work in parallel.

Do not return merely a proposed architecture or another implementation prompt.

Continue through implementation, integration, debugging and local build verification.

The required outcome is a complete, locally runnable Legacy Technology Risk Intelligence Platform that performs real technology discovery, contextual cybersecurity risk assessment, risk management planning, legacy reduction optimisation, technology rationalisation and PSPF Direction 002-2026 assessment support.

Build the software.