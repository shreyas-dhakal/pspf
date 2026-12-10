# Orchestration & integration checklist

Branches (max 4 concurrent agents), all pushed to `origin` (GitHub):
- `feature/discovery-intelligence` (A1)
- `feature/risk-policy-intelligence` (A2)
- `feature/planning-intelligence` (A3)
- `feature/frontend` (A4)

Rules: commit often, push your branch to origin regularly, don't edit files owned by another agent (see ARCHITECTURE.md), request schema changes from lead, rebase on `main` before reporting done.

## Integration checklist (lead)
- [x] Foundation committed + pushed (compose, models, auth, jobs, evidence)
- [x] Initial Alembic migration generated and applies on empty DB
- [x] A1 merged: imports → assets → lifecycle → vulns → classification working
- [x] A2 merged: documents → context → risk → policy working
- [x] A3 merged: graph → treatments → optimisation → reports working
- [x] A4 merged: all routes wired to real APIs, typecheck + build pass
- [x] `docker compose up --build` healthy; scanners present; `make sync-intelligence` works
- [x] Org isolation test, auth test, classification/risk/optimisation unit tests pass
- [x] README + docs complete; no mock data anywhere

## Remaining / unverified (as of last integration)
- [ ] Live OpenAI calls (extraction, embeddings, AI treatment narratives) - needs `OPENAI_API_KEY`
- [ ] Business Context upload, Controls assessments, Rationalisation and Targets exercised with real data
- [ ] Private Git authentication
- [ ] Remote/real-world osquery fleet import
