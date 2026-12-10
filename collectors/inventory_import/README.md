# Inventory and scanner imports

Download inventory and infrastructure CSV templates and JSON schemas from `GET /api/v1/imports/templates`. CSV uses one row per asset. JSON accepts an `assets` array or a top-level array. CSV encodes structured attributes, licences and locations as JSON cells.

Upload the file with `POST /api/v1/imports` and a multipart `kind` of `csv`, `json`, `infra`, `repo_zip`, `cyclonedx`, `spdx` or `osquery`. Use CycloneDX JSON or SPDX 2.x JSON. Assign distinct, stable `deployment_id` values to independently deployed instances. Use a consistent multipart `source_key` for repeated scans of one inventory cohort. Select `scope_id` to keep independent assessment scopes separate. An `asset_id` target may be used with an SBOM or repository import when that asset is already registered in the same scope.

`POST /api/v1/imports/git` accepts `url` and `authorised: true`. Git imports use an exact HTTPS host allow-list configured by `GIT_IMPORT_ALLOWED_HOSTS`, no HTTP redirects, no Git hooks or submodules, and no checkout of executable contents. Use public read-only repositories accessible to the worker. `POST /api/v1/imports/docker-image` accepts `image` and `authorised: true`. Import a public Docker Hub reference pinned as `owner/repository@sha256:<digest>`.

Import and intelligence endpoints return a job ID. Poll `/api/v1/jobs/{id}` for progress and the resulting snapshot. The worker uses Syft for repository and image software inventory and Grype and Trivy for SBOM vulnerability matching. Scanner databases and staged uploads use shared storage. Scanner failures or partial coverage are included in job results. Use `make sync-intelligence` to refresh lifecycle and vulnerability sources and queue package and lifecycle assessments for inventoried organisations.

A source checkout or image establishes a declared dependency. osquery imports establish observed deployment. An inventory match is evidence of package applicability and does not show exploitability.
