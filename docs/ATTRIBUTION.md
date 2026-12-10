# Open-source attribution and licences

This project invokes or depends on the following open-source projects and public data sources. Licences are listed from each project's published terms at the time of writing; **verify current terms before redistributing images or data**, and review transitive Python/npm licences with your own tooling (`pip-licenses`, `license-checker`).

| Component | Role | Licence (upstream) |
|---|---|---|
| [Syft](https://github.com/anchore/syft), [Grype](https://github.com/anchore/grype) | SBOM + vulnerability matching (invoked as binaries) | Apache-2.0 |
| [Trivy](https://github.com/aquasecurity/trivy) | Container/config analysis (invoked as binary) | Apache-2.0 |
| [osquery](https://github.com/osquery/osquery) | Endpoint inventory (query pack; not bundled) | Apache-2.0 / GPL-2.0 dual |
| [OSV](https://github.com/google/osv.dev) | Vulnerability data API | Apache-2.0 (code); per-source data licences |
| [endoflife.date](https://github.com/endoflife-date/endoflife.date) | Lifecycle data API | MIT |
| [purl-spec](https://github.com/package-url/purl-spec) / `packageurl-python` | Package identity | MIT / Apache-2.0 |
| [CycloneDX](https://github.com/CycloneDX/specification) | SBOM format | Apache-2.0 |
| [Tree-sitter](https://github.com/tree-sitter/tree-sitter) | Static import analysis | MIT |
| [NetworkX](https://github.com/networkx/networkx) | Graph algorithms | BSD-3-Clause |
| [OR-Tools](https://github.com/google/or-tools) | Optimisation (CP-SAT) | Apache-2.0 |
| [WeasyPrint](https://github.com/Kozea/WeasyPrint) | PDF reports | BSD-3-Clause |
| FastAPI, SQLAlchemy, Alembic, Celery, Pydantic, HTTPX, Tenacity | Backend | MIT / BSD / Apache-2.0 |
| Next.js, React, shadcn/ui, Tailwind, TanStack, Recharts, React Flow, Lucide | Frontend | MIT / ISC (React Flow: MIT) |
| Graphify (optional) | Only its exported graph JSON is read; no code is bundled | not reviewed here |

Data sources used under their own terms: CISA Known Exploited Vulnerabilities catalogue, FIRST EPSS (cite FIRST when using scores), NVD (NIST), vendor advisories, and the Australian Government PSPF / ACSC publications cited in the policy pack (attributed with source URLs in `knowledge/frameworks/`).
