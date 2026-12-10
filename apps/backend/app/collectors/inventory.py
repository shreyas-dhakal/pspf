import csv
import io
import json
import tomllib
from itertools import islice

from packageurl import PackageURL

from app.engines.normalisation.identity import Observation

MAX_ROWS = 200_000


def json_document(path):
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def read_inventory(path, kind):
    if kind == "csv" or (kind == "infra" and path.suffix == ".csv"):
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames or "name" not in reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
                raise ValueError("CSV requires a unique header containing name")
            rows = [{key: value for key, value in row.items() if value not in ("", None)}
                    for row in islice(reader, MAX_ROWS + 1)]
            for row in rows:
                for key in ("attributes", "locations", "licenses"):
                    if key in row:
                        row[key] = json.loads(row[key])
    else:
        document = json_document(path)
        rows = document.get("assets") if isinstance(document, dict) else document
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ValueError("Inventory must contain an assets array within the row limit")
    return [Observation.model_validate(row) for row in rows]


CYCLONEDX_TYPES = {"application": "application", "framework": "framework", "library": "library",
                   "container": "container", "operating-system": "operating_system", "device": "hardware",
                   "firmware": "custom", "platform": "runtime", "service": "third_party_system",
                   "database": "database"}


def cyclone_components(document):
    if document.get("bomFormat") != "CycloneDX":
        raise ValueError("Expected CycloneDX JSON")
    pending = list(document.get("components", []))
    output = []
    while pending:
        item = pending.pop()
        pending.extend(item.get("components", []))
        if item.get("type") == "file":
            continue
        if len(output) >= MAX_ROWS:
            raise ValueError("SBOM exceeds component limit")
        location = [prop["value"] for prop in item.get("properties", [])
                    if prop.get("name") in {"syft:location:0:path", "syft:location:0:realPath"} and "value" in prop]
        distro = {prop["name"]: prop.get("value") for prop in item.get("properties", [])
                  if prop.get("name", "").startswith(("syft:metadata:", "syft:distro:"))}
        licenses = [entry["license"].get("id") or entry["license"].get("name")
                    if entry.get("license") else entry.get("expression") for entry in item.get("licenses", [])]
        output.append(Observation(
            name=item["name"], asset_type=CYCLONEDX_TYPES.get(item.get("type"), "unknown"),
            purl=item.get("purl"), cpe=item.get("cpe"), version=item.get("version"),
            vendor=item.get("publisher"), locations=location, licenses=list(filter(None, licenses)),
            attributes=distro,
        ))
    return output


def spdx_components(document):
    if not document.get("spdxVersion", "").startswith("SPDX-2."):
        raise ValueError("Expected SPDX 2.x JSON")
    packages = document.get("packages", [])
    if len(packages) > MAX_ROWS:
        raise ValueError("SBOM exceeds component limit")
    output = []
    for item in packages:
        identifiers = {ref.get("referenceType"): ref.get("referenceLocator") for ref in item.get("externalRefs", [])}
        declared = item.get("licenseDeclared")
        output.append(Observation(
            name=item["name"], asset_type="library", version=item.get("versionInfo"),
            purl=identifiers.get("purl"), cpe=identifiers.get("cpe23Type") or identifiers.get("cpe22Type"),
            licenses=[declared] if declared not in {None, "NONE", "NOASSERTION"} else [],
            locations=[item["packageFileName"]] if item.get("packageFileName") else [],
        ))
    return output


def osquery_hosts(path):
    raw = path.read_text(encoding="utf-8-sig")
    try:
        document = json.loads(raw)
        entries = document if isinstance(document, list) else [document]
    except json.JSONDecodeError:
        entries = [json.loads(line) for line in io.StringIO(raw) if line.strip()]
    hosts = {}
    for entry in entries:
        hostname = entry.get("hostIdentifier") or entry.get("host_identifier")
        name = str(entry.get("name", "")).removeprefix("pack_legacy_inventory_")
        if not hostname or not name or entry.get("action") == "removed":
            continue
        rows = (entry.get("snapshot") if "snapshot" in entry else [entry["columns"]] if "columns" in entry else [])
        hosts.setdefault(hostname, {}).setdefault(name, []).extend(rows)
    if not hosts:
        raise ValueError("No osquery host results with a host identifier and query name")
    return hosts


OSQUERY_PACKAGES = {"deb_packages": "deb", "rpm_packages": "rpm", "homebrew_packages": "brew",
                   "python_packages": "pypi", "apps": None, "programs": None}


def osquery_components(queries):
    for key, ecosystem in OSQUERY_PACKAGES.items():
        for row in queries.get(key, []):
            name = row.get("name")
            version = row.get("version")
            if name:
                if ecosystem == "rpm" and version:
                    release = row.get("release")
                    epoch = row.get("epoch")
                    version = (f"{epoch}:" if epoch and epoch != "0" else "") + version + (f"-{release}" if release else "")
                qualifiers = {"arch": row["arch"]} if row.get("arch") else {}
                purl = PackageURL(ecosystem, name=name, version=version, qualifiers=qualifiers).to_string() if ecosystem else None
                yield Observation(name=name, version=version, asset_type="library", purl=purl,
                                  locations=[row["path"]] if row.get("path") else [],
                                  deployment_state="observed_deployed")


LANGUAGES = {".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript", ".ts": "TypeScript",
             ".tsx": "TypeScript", ".go": "Go", ".rs": "Rust", ".rb": "Ruby", ".java": "Java",
             ".kt": "Kotlin", ".scala": "Scala", ".php": "PHP", ".cs": "C#", ".swift": "Swift",
             ".c": "C", ".cpp": "C++", ".sh": "Shell"}
FRAMEWORKS = {"django", "flask", "fastapi", "express", "react", "next", "vue", "svelte", "angular",
              "spring", "spring-boot", "spring-boot-starter-web", "rails", "laravel", "gin", "actix-web"}
MANIFESTS = {"package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "Pipfile", "Pipfile.lock",
             "pyproject.toml", "requirements.txt", "poetry.lock", "uv.lock", "go.mod", "go.sum",
             "cargo.toml", "cargo.lock", "pom.xml", "build.gradle", "gemfile", "gemfile.lock",
             "composer.json", "composer.lock", "dockerfile", "docker-compose.yml", "docker-compose.yaml",
             "compose.yml", "compose.yaml"}
COMPOSE_NAMES = {"compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml"}


def repository_context(root, components):
    from app.collectors.yaml_input import compose_services

    languages, manifests, frameworks = set(), [], set()
    services = []
    for package in components:
        if package.name.casefold() in FRAMEWORKS:
            frameworks.add(package.name.casefold())
    for file in root.rglob("*"):
        if file.is_symlink() or not file.is_file() or ".git" in file.relative_to(root).parts:
            continue
        relative = file.relative_to(root).as_posix()
        suffix = file.suffix.lower()
        if suffix in LANGUAGES:
            languages.add(LANGUAGES[suffix])
        if file.name.lower() in MANIFESTS:
            manifests.append(relative)
        if file.stat().st_size > 256_000:
            continue
        try:
            if file.name.lower() in COMPOSE_NAMES:
                services.extend(compose_services(file.read_text(encoding="utf-8"), relative))
            elif file.name == "Dockerfile":
                for line in file.read_text(encoding="utf-8").splitlines():
                    words = line.split()
                    if len(words) > 1 and words[0].upper() == "FROM":
                        image = next((word for word in words[1:] if not word.startswith("--")), "")
                        if image and "$" not in image and image != "scratch":
                            services.append({"name": image, "image": image, "path": relative, "kind": "base_image"})
            elif file.name == "package.json":
                package = json_document(file)
                for key in ("dependencies", "devDependencies", "peerDependencies"):
                    frameworks.update(set((package.get(key) or {})) & FRAMEWORKS)
            elif file.name == "pyproject.toml":
                project = tomllib.loads(file.read_text(encoding="utf-8"))
                for requirement in project.get("project", {}).get("dependencies", []):
                    from packaging.requirements import Requirement
                    name = Requirement(requirement).name.casefold()
                    if name in FRAMEWORKS:
                        frameworks.add(name)
        except (ValueError, TypeError, UnicodeError):
            continue
    return {"languages": sorted(languages), "frameworks": sorted(frameworks), "manifests": sorted(manifests),
            "declared_services": services}
