# Orchestration & integration checklist

Branches (max 4 concurrent agents), all pushed to `origin` (GitHub):
- `feature/discovery-intelligence` (A1)
- `feature/risk-policy-intelligence` (A2)
- `feature/planning-intelligence` (A3)
- `feature/frontend` (A4)

Rules: commit often, push your branch to origin regularly, don't edit files owned by another agent (see ARCHITECTURE.md), request schema changes from lead, rebase on `main` before reporting done.

## Integration checklist (lead)
- [ ] Foundation committed + pushed (compose, models, auth, jobs, evidence)
- [ ] Initial Alembic migration generated and applies on empty DB
- [ ] A1 merged: imports → assets → lifecycle → vulns → classification working
- [ ] A2 merged: documents → context → risk → policy working
- [ ] A3 merged: graph → treatments → optimisation → reports working
- [ ] A4 merged: all routes wired to real APIs, typecheck + build pass
- [ ] `docker compose up --build` healthy; scanners present; `make sync-intelligence` works
- [ ] Org isolation test, auth test, classification/risk/optimisation unit tests pass
- [ ] README + docs complete; no mock data anywhere
