# Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `localhost:3000`/`8000` return another app's 404 | Another local process owns the port. Set `FRONTEND_PORT`/`BACKEND_PORT` in `.env`, update `NEXT_PUBLIC_API_BASE` + `CORS_ORIGINS`, `docker compose up --build -d`. |
| Frontend calls fail with CORS/network errors | `NEXT_PUBLIC_API_BASE` is baked at build time: rebuild `frontend` after changing it; ensure `CORS_ORIGINS` includes the frontend origin. |
| Import succeeds but 0 components | Archive had no lockfile/manifest the scanner understands (Syft does not resolve `pyproject.toml` without a lock). Add lockfiles (`requirements.txt`, `package-lock.json`, `go.mod`, …) or upload an SBOM. |
| Scan shows `vulnerability_coverage: unassessed` | Grype/Trivy database missing or invalid. Run `make sync-intelligence`; check `docker compose exec worker grype db status`. The result is "unassessed", not "no vulnerabilities". |
| Job stuck in `queued` | Worker not running or Redis unreachable: `docker compose ps`, `docker compose logs worker redis`. |
| `beat` exits with permission denied | Schedule file must be writable (compose uses `/tmp/celerybeat-schedule`). |
| Treatment/roadmap shows no benefit | Estimates are intentionally unavailable until a user adds evidence-backed effort/cost/risk-reduction on the treatment option; the solver only schedules projects that have them. |
| 403 on org endpoints | Send `X-Organisation-Id` and be a member with a sufficient role (viewer < analyst < approver < admin < owner). |
| PDF export fails locally on macOS | `brew install pango` and export `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib`. |
| Embedding dimension errors | `EMBEDDING_DIMENSIONS` must equal the embedding model's output; to change run `python -m app.engines.business_context.reembed --reset-column`. |
| Policy pages 500 on first load | Fixed by seeding lock; if seen, run `docker compose exec backend python -m app.engines.policy.loader`. |

Logs: `make logs`. Health: `make health`. Interactive API: `/docs`.
