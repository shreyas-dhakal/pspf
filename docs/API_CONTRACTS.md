# API contracts

Base: `/api/v1`. All org-scoped endpoints need `Authorization: Bearer` + `X-Organisation-Id`.
Pagination: `?page=1&page_size=50` → `{items,total,page,page_size}`. Long operations return `202 {job_id}`.

## Implemented by lead (foundation)
- `GET /health`
- `POST /auth/register {email,password(>=12),display_name}` · `POST /auth/login → {access_token}` · `GET /auth/me`
- `POST /organisations {name}` · `GET /organisations` · `POST|GET /organisations/scopes`
- `GET /jobs?kind=` · `GET /jobs/{id}` · `POST /jobs/{id}/cancel`

## Agreed route groups (owner implements; agree shape in PR, keep names)
**A1 discovery**: `/imports` (POST multipart: csv|json|repo_zip|cyclonedx|spdx|osquery|infra; POST git/docker-image JSON; GET templates `/imports/templates/{name}`), `/scans`, `/assets` (list/filter, detail, manual create, `/{id}/components|lifecycle|vulnerabilities|history`), `/applications`, `/components`, `/lifecycle` (upcoming deadlines, support records CRUD, sync), `/legacy` (classifications, summary, recompute), `/vulnerabilities` (findings list/filter, status update with justification, sync, snapshot diffs).
**A2 risk-policy**: `/business-context` (documents upload, capabilities, processes, owners, extracted items review, missing-information), `/risks` (scenarios, assessments, matrix config, recalc, bulk review, export), `/controls`, `/policies` (frameworks, requirements tree, assessments, coverage), `/evidence` (search, detail, links, manual upload), `/assessments`, `/notifications`, `/settings`.
**A3 planning**: `/relationships` (CRUD + review confirm/reject), `/graph` (build, node/neighbours, upstream/downstream, impact, blast-radius, cycles, shared deps), `/treatments`, `/rationalisation`, `/targets` (baseline, proposed, user-defined, feasibility), `/roadmaps` (optimise → job, scenarios, schedule), `/reports` (generate → job, versions, approve, download pdf/csv/json).

Cross-agent read dependencies (call functions, not HTTP): A2/A3 read assets/findings/classifications via models; A3 reads risk assessments from A2 models; A2 policy engine reads counts from A1/A3 tables. Use only the shared `app.models`.
