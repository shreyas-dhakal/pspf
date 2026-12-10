# Legacy Technology Risk Intelligence Platform

Self-hostable platform for discovering technology estates, identifying legacy/unsupported technology, assessing contextual cyber risk, and producing evidence-backed risk management plans aligned to PSPF Direction 002-2026. It does not certify compliance and is not government-approved.

Full product spec: [docs/INFO.md](docs/INFO.md) · Architecture & agent contracts: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

## Quick start
```bash
cp .env.example .env     # set SECRET_KEY; add OPENAI_* only if enabling AI
docker compose up --build -d
make health
```
Frontend: http://localhost:3000 · API docs: http://localhost:8000/docs

Make targets: `setup start stop migrate logs health sync-intelligence`.

## Status
Under active development. See `docs/ORCHESTRATION.md` for the integration checklist.
