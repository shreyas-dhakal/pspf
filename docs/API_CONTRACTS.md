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

## A2 risk-policy (implemented; `/docs` is authoritative)
- `/settings` GET all · `GET|PUT /settings/risk` (admin; labelled 1-5 matrix, thresholds, appetite, escalation rules, critical processes, acceptance authority; versioned) · `GET|PUT /settings/ai` (admin; per-org egress) · `GET /settings/ai/usage` · `GET|PUT /settings/retention` + `POST /settings/retention/apply?dry_run=` · `GET|PUT /settings/notifications` (own prefs).
- `/business-context`: `POST /documents` (multipart pdf|docx|txt|md|csv → 202 job) · `GET /documents[/{id}[/chunks]]` · `GET /search?q=` (vector if AI+embeddings, else keyword) · `capabilities|processes|owners` CRUD + `/review` · `extracted-items` + `/{id}/review` (confirm|reject|modify) · `mappings` (list, manual create, `/propose` → job, `/{id}/review`) · `missing-information` (ranked; `PATCH /{id}`, `POST /refresh` → job) · `GET /status`.
- `/risks`: list (filter/sort/search/pagination) · `/export.csv` · `/matrix` · `POST /` manual scenario · `/{id}` detail with explanation/history/evidence · `PATCH /{id}` · `/{id}/recalculate` · `POST /recalculate` (job) · `/bulk-review` · `/{id}/acceptance`.
- `/controls`: CRUD · `POST /{id}/assessments` (evidenced effectiveness needs real evidence ids) · `GET /assessments` · `POST /catalogues/import` (admin).
- `/policies`: `GET /frameworks` · `GET /versions/{id}/requirements` (tree) · `GET /requirements/{id}` · `POST /requirements/{id}/assessments` (append-only; org_confirmed/not_applicable need approver + justification) · `POST /requirements/{id}/evidence` · `POST /assessments/refresh` · `GET /coverage` (counts only, no percentage) · `POST /guidance-imports` (admin; org-private).
- `/evidence`: search/filter · `GET /{id}` · `POST /{id}/links` · `DELETE /{id}/links/{link}` · `POST /manual` (multipart) · `PATCH /{id}/verification`.
- `/assessments`: `/overview` · `/history` · `POST /recalculate` (job). `/notifications`: list, unread-count, read, read-all, preferences. `/monitoring`: `/status`, `POST /sweep` (job), `POST /change-events`.
- Python: `from app.engines.monitoring import emit_change_event` → `emit_change_event(db, org_id, kind, asset_ids)` (creates a `monitoring.change_event` job; `run_inline=True` runs it directly). Classification hook: `app.engines.monitoring.events.register_reclassify_hook(fn(db, org_id, asset_ids) -> dict)` or expose `app.engines.legacy_classification.reclassify_assets`.
- Conventions: business-process→asset mappings are `asset_relationships` rows `(business_process) -DEPENDS_ON-> (asset)`; only `review_status=confirmed` mappings affect risk. Evidence↔requirement links use `relation = "supports"` or `"supports:<required_evidence_key>"`. Auto-generated scenarios have title prefix `Exploitation of weaknesses in `.
- Embeddings: `document_chunks.embedding vector(N)`, N = env `EMBEDDING_DIMENSIONS` (default 1536 ≙ text-embedding-3-small); must equal the dimension of `OPENAI_EMBEDDING_MODEL`. To change: set the env and run `python -m app.engines.business_context.reembed --reset-column`.
- Policy seeding: `python -m app.engines.policy.loader` (also lazy on first `/policies` call). Data: `knowledge/frameworks/*.json`.
