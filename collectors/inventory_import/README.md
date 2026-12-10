# Inventory and scanner imports

Download inventory and infrastructure CSV templates and JSON schemas from `GET /api/v1/imports/templates`. CSV uses one row per asset. JSON accepts an `assets` array or a top-level array. CSV encodes structured attributes, licences and locations as JSON cells.

Upload the file with `POST /api/v1/imports` and a multipart `kind` of `csv`, `json`, `infra`, `repo_zip`, `cyclonedx`, `spdx` or `osquery`. Use CycloneDX JSON or SPDX 2.x JSON. Assign distinct, stable `deployment_id` values to independently deployed instances. Use a consistent multipart `source_key` for repeated scans of one inventory cohort. Select `scope_id` to keep independent assessment scopes separate. An `asset_id` target may be used with an SBOM or repository import when that asset is already registered in the same scope.

`POST /api/v1/imports/git` accepts `url` and `authorised: true`. Git imports use an exact HTTPS host allow-list configured by `GIT_IMPORT_ALLOWED_HOSTS`. The worker performs a shallow bare clone with redirects, hooks and submodules disabled, then extracts a fresh archive of the tracked files. For an approved private Git host, an operator can configure a read-only Authorization header in `GIT_IMPORT_AUTH_<HOST>` in the worker environment, with dots and hyphens replaced by underscores and the host uppercased. For example, the worker uses `GIT_IMPORT_AUTH_GITHUB_COM` for GitHub.

`POST /api/v1/imports/docker-image` accepts `image` and `authorised: true`. Import a public Docker Hub reference pinned as `owner/repository@sha256:<digest>`. The collector scans the Linux AMD64 variant of a multi-platform image and rejects foreign layer URLs.

Import and intelligence endpoints return a job ID. Poll `/api/v1/jobs/{id}` for progress and the resulting snapshot. The worker uses Syft for repository and image software inventory and Grype and Trivy for SBOM vulnerability matching. Scanner databases and staged uploads use shared storage. Scanner failures or partial coverage are included in job results. Use `make sync-intelligence` to refresh lifecycle and vulnerability sources and queue package and lifecycle assessments for inventoried organisations.

Use a current Grype release that supports database schema v6. Anchore retired public v5 updates in March 2026. [Anchore schema v5 end-of-life announcement](https://oss.anchore.com/docs/announcements/grype-db-v5-eol/)

A source checkout or image establishes a declared dependency. osquery imports establish observed deployment. An inventory match is evidence of package applicability and does not show exploitability.

For a reviewed Business Context extraction, use the extracted-item modification workflow to add `asset_id`, `criterion` and `value` to its payload. The criterion uses a Category B key from `GET /api/v1/legacy/definition`. A confirmed, evidence-backed value of `true` or `false` is used by the next classification run. Analysts can also record direct assessments at `POST /api/v1/legacy/criteria`.
