# Legacy Technology Risk Intelligence Platform

Self-hostable platform that discovers a technology estate, identifies legacy/unsupported technology, assesses contextual cyber risk, and produces evidence-backed risk management plans, remediation roadmaps and reports aligned to **PSPF Direction 002-2026**.

It supports assessment work. It is **not** government-approved or accredited and does **not** certify compliance. Recommendations are advisory; the platform is read-only with respect to assessed infrastructure and never submits anything to government.

Full product spec: [docs/INFO.md](docs/INFO.md) · Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · API: [docs/API_CONTRACTS.md](docs/API_CONTRACTS.md) (live OpenAPI at `/docs`) · Ops: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) · Attribution: [docs/ATTRIBUTION.md](docs/ATTRIBUTION.md)

## Quick start
```bash
cp .env.example .env          # set SECRET_KEY; optionally AI settings (below)
docker compose up --build -d   # or: make setup && make start
make health
make sync-intelligence         # downloads lifecycle, OSV, KEV, EPSS, NVD and scanner databases
```
- Frontend: http://localhost:3000 · API docs: http://localhost:8000/docs
- If ports 3000/8000 are taken, set `FRONTEND_PORT` / `BACKEND_PORT` in `.env` and keep `NEXT_PUBLIC_API_BASE` and `CORS_ORIGINS` consistent (the frontend bakes the API URL at build time, so rebuild after changing it).

Make targets: `setup start stop migrate logs health sync-intelligence test lint`.

Services: `db` (Postgres + pgvector), `redis`, `backend` (FastAPI; runs migrations on start), `worker` (Celery + Syft/Grype/Trivy), `beat` (schedules), `frontend` (Next.js). No Docker socket is mounted; the worker drops all capabilities.

## First workflow
1. Register, create an organisation and an assessment scope.
2. **Integrations → Imports**: upload a CSV/JSON inventory, repository ZIP (needs lockfiles/manifests for dependency discovery), CycloneDX/SPDX SBOM, osquery results, or register a Git repo / Docker image. Templates: `GET /api/v1/imports/templates`.
3. Run **sync-intelligence** once so lifecycle and vulnerability data exist; scans without a valid scanner database are reported as *unassessed*, never as clean.
4. Review Legacy Technology, Vulnerabilities, upload business documents, review inferred context, recalculate risks, generate treatments per risk, add **evidence-backed estimates** to treatments, then optimise the roadmap and generate/approve/export reports.
5. Regulatory Frameworks shows PSPF requirement status and evidence. There is deliberately no aggregate compliance percentage.

Treatment and roadmap estimates (effort, cost, risk reduction) are never invented: they stay unavailable until a user supplies them with evidence, and the optimiser only schedules projects that have them.

## AI (optional)
```
AI_ENABLED=true
AI_ALLOW_EXTERNAL_TRANSMISSION=true   # explicit egress consent, also settable per organisation
OPENAI_API_KEY=...
OPENAI_MODEL=...                      # no model id is hardcoded
OPENAI_EMBEDDING_MODEL=...            # set EMBEDDING_DIMENSIONS to match (default 1536)
```
With AI disabled, inventory, lifecycle, vulnerabilities, legacy classification, graph, deterministic risk, optimisation and reports all work. AI only extracts/proposes from evidence and its output is schema- and evidence-reference-validated. Live model calls have not been verified in this repository without a key.

## Development
```bash
cd apps/backend && uv venv --python 3.12 .venv && uv pip install -e . pytest
DATABASE_URL=postgresql+psycopg://user@host/db .venv/bin/python -m pytest -q
cd apps/frontend && npm ci && npm run typecheck && npm run lint && npm run build
```
Report export uses WeasyPrint (needs Pango; installed in the Docker image; on macOS use `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib` after `brew install pango`).

## Status and known limits
See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#known-limits). The PSPF policy pack encodes only requirements found in the official Direction PDF; explanatory notes were not retrievable and are not represented.
