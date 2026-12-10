# Architecture (contract for all agents)

Modular monolith. Frontend (Next.js) → REST `/api/v1` (FastAPI) → PostgreSQL(+pgvector) / Redis; Celery worker runs jobs and scanners.
Source spec: `docs/INFO.md`. **That file wins over this one on product requirements.**

## Layout (physical)
- `apps/backend/app/` — single Python package `app`.
  - `core/` config, db base/mixins, security (auth + `require_org`), evidence service. **Lead-owned.**
  - `models/` SQLAlchemy models (shared schema). **Lead-owned. Schema changes need lead approval** (message lead via Orca; small additive columns are fine if you tell lead).
  - `api/v1/<name>.py` — a module exposing `router` is auto-mounted at `/api/v1/<name-with-hyphens>` (no edits to `main.py`).
  - `engines/<engine>/` — domain logic per spec §5 (normalisation, lifecycle, vulnerability, legacy_classification, dependency_graph, business_context, risk_assessment, policy, treatment, rationalisation, optimisation, reporting).
  - `jobs/` Celery app. Register handlers with `@register("kind")` and add one import line in `jobs/handlers.py`. Periodic jobs go in `jobs/schedule.py`.
  - `ai/` provider abstraction (`provider.py` interface).
- `collectors/<tool>/` — thin wrappers/docs for syft, grype, trivy, osquery, inventory_import (Python code lives under `app/engines/...` or `apps/backend/app/collectors/` if you need importable code; keep `collectors/` for docs, osquery packs, CSV templates, schemas).
- `knowledge/` — policy packs (JSON/YAML), vendor guidance, control catalogues. Mounted into backend image.
- `apps/frontend/` — Next.js App Router.

## Hard rules
1. Every org-owned query filters on `ctx.organisation_id` from `require_org(min_role)`. Never trust ids from the body for tenancy.
2. Evidence is created ONLY via `app.core.evidence.record_evidence`. Observations ≠ inferences. Unknown stays unknown.
3. Assessments/classifications/risk are append-only with `is_current`; never overwrite history.
4. Long work = Celery job via `create_job` + `enqueue`; handlers use `JobContext.progress`. Never block HTTP.
5. LLM never decides legacy/compliance status; rules do. AI output must be Pydantic-validated with evidence ids validated by `validate_evidence_refs`.
6. No mock data, no fabricated findings/orgs/policy text. Real tools, real APIs, honest empty states.
7. Never execute uploaded code; archive extraction needs traversal/size/count limits; Git/URL imports restricted to allow-listed hosts (SSRF).
8. Recommendations are advisory only; platform is read-only vs assessed infrastructure.
9. Don't add paid-service dependencies. No Docker socket mounts, no privileged containers.

## Ownership (see docs/ORCHESTRATION.md for branches)
| Agent | Engines / API modules |
|---|---|
| A1 discovery | `collectors`, `engines/normalisation,lifecycle,vulnerability,legacy_classification`; api: `imports, scans, assets, applications, components, lifecycle, legacy, vulnerabilities` |
| A2 risk-policy | `ai/`, `engines/business_context,risk_assessment,policy`; api: `business_context, risks, controls, policies, evidence, assessments, notifications, settings`; `knowledge/frameworks` |
| A3 planning | `engines/dependency_graph,treatment,rationalisation,optimisation,reporting`; api: `relationships, graph, treatments, rationalisation, targets, roadmaps, reports` |
| A4 frontend | `apps/frontend` only |
| Lead | `core/`, `models/`, `jobs/`, auth/organisations/jobs/health APIs, compose, docs, integration |

## Shared contracts
- Auth: `POST /api/v1/auth/register|login`, `GET /me`. Send `Authorization: Bearer <token>` and `X-Organisation-Id: <uuid>` on every org-scoped call.
- List endpoints return `{"items": [...], "total": n, "page": p, "page_size": s}`; errors use FastAPI default `{"detail": ...}`.
- Job-starting endpoints return `202 {"job_id": "..."}`; poll `GET /api/v1/jobs/{id}`.
- Enumerations (status strings) are documented in comments on the models; use them verbatim.
- Full endpoint list and payloads: `docs/API_CONTRACTS.md` (agents extend their own section when they add routes; FastAPI `/docs` is the source of truth at runtime).
