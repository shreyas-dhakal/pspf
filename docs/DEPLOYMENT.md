# Deployment

## Local / single host
`docker compose up --build -d`. Persistent volumes: `pgdata` (database), `redisdata`, `storage` (uploads, reports; `STORAGE_ROOT`), `scancache` (Grype/Trivy databases). Back up `pgdata` and `storage` together.

## Production considerations
Self-hosting does not by itself satisfy any government security requirement; assess the deployment against your own obligations.
- Set a strong `SECRET_KEY`, change the Postgres credentials, do not publish Postgres/Redis ports, and put the frontend and API behind TLS (reverse proxy). Restrict `CORS_ORIGINS`.
- Run `backend`/`worker` as the provided unprivileged user; keep `cap_drop: ALL` and `no-new-privileges`. Never mount the Docker socket. Docker image scanning pulls images by name from registries; keep egress to registries restricted and review `GIT_IMPORT_ALLOWED_HOSTS`.
- Egress: needed only for intelligence sync (endoflife.date, OSV, CISA KEV, FIRST EPSS, NVD, scanner DBs), allow-listed Git hosts and, if enabled, OpenAI. Leave `AI_ENABLED=false` (default) to send nothing to a model provider.
- Retention: configure per organisation in Settings (`/settings/retention`); uploaded archives are extracted to isolated temp directories and deleted per `TEMP_RETENTION_HOURS`.
- Scale workers with `docker compose up -d --scale worker=N`. Beat must run as a single instance.
- Migrations run automatically on backend start (`alembic upgrade head`); run `make migrate` manually when needed. Lockfiles: `apps/backend/uv.lock` / `requirements.lock.txt` (regenerate with `uv lock && uv export --frozen --no-hashes --no-emit-project --all-extras -o requirements.lock.txt`), `apps/frontend/package-lock.json`.
- Scanner versions are pinned by build args in `apps/backend/Dockerfile`; bump them deliberately and re-verify.

## Intelligence synchronisation
`make sync-intelligence` (also scheduled by beat) refreshes lifecycle data, OSV, KEV, EPSS, NVD and the scanner databases and records freshness per source (`source_freshness`). `NVD_API_KEY` is optional but raises rate limits.

## Known limits
- Live OpenAI behaviour (extraction, embeddings, AI treatment narratives) is untested without a key.
- Private Git authentication is untested. Remote discovery is not performed: hosts are only inventoried from osquery output you supply (`collectors/osquery/`).
- PSPF pack covers the Direction PDF only; Systems of Government Significance requirements are limited to what that document states. Authorised users can import additional official guidance.
- Graphify adapter consumes exported graph JSON only.
- No automatic submission to Home Affairs or any authority.
