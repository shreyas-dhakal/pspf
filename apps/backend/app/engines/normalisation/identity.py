import re
import shutil
import subprocess
import uuid
from hashlib import sha256
from typing import Any, Literal

from packageurl import PackageURL
from packaging.version import InvalidVersion, Version
from pydantic import BaseModel, ConfigDict, Field, field_validator

ASSET_TYPES = frozenset({
    "application", "operating_system", "runtime", "framework", "library", "database",
    "container", "server", "virtual_machine", "network_equipment", "protocol",
    "cloud_service", "third_party_system", "hardware", "custom", "unknown",
})


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=512)
    asset_type: str = Field(default="unknown", max_length=32)
    vendor: str | None = Field(default=None, max_length=255)
    version: str | None = Field(default=None, max_length=128)
    purl: str | None = Field(default=None, max_length=1024)
    cpe: str | None = Field(default=None, max_length=1024, pattern=r"^cpe:(2\.3:|/)")
    deployment_id: str | None = Field(default=None, max_length=255)
    source_id: str | None = Field(default=None, max_length=255)
    parent_asset_id: uuid.UUID | None = None
    deployment_state: Literal["declared", "observed_deployed", "unknown"] = "unknown"
    external_exposure: Literal["public", "internal", "isolated", "unknown"] = "unknown"
    environment: str | None = Field(default=None, max_length=32)
    attributes: dict[str, Any] = Field(default_factory=dict)
    locations: list[str] = Field(default_factory=list)
    licenses: list[str] = Field(default_factory=list)

    @field_validator("asset_type")
    @classmethod
    def valid_type(cls, value):
        if value not in ASSET_TYPES:
            raise ValueError("Unrecognised asset type")
        return value

    @field_validator("purl")
    @classmethod
    def normalize_purl(cls, value):
        return PackageURL.from_string(value).to_string() if value else None


def package_identity(purl):
    package = PackageURL.from_string(purl)
    return PackageURL(package.type, package.namespace, package.name, qualifiers=package.qualifiers).to_string()


def canonical_key(observation, instance):
    if observation.purl:
        identity = package_identity(observation.purl)
    elif observation.cpe:
        parts = re.split(r"(?<!\\):", observation.cpe.lower())
        keep = 5 if parts[1] == "2.3" else 4
        identity = ":".join(parts[:keep])
    else:
        identity = f"{(observation.vendor or '').casefold()}:{observation.name.casefold()}"
    root = [observation.asset_type, identity, str(instance), observation.environment or ""]
    if observation.asset_type in {"library", "framework", "runtime", "operating_system"}:
        version = observation.version
        if observation.purl:
            package = PackageURL.from_string(observation.purl)
            version = package.version or version
            if version and package.type == "pypi":
                try:
                    parsed = Version(version)
                    release = list(parsed.release)
                    while len(release) > 1 and release[-1] == 0:
                        release.pop()
                    normalized = ".".join(map(str, release))
                    if parsed.epoch:
                        normalized = f"{parsed.epoch}!{normalized}"
                    version = normalized + parsed.public.removeprefix(parsed.base_version)
                    if parsed.local:
                        version += "+" + parsed.local
                except InvalidVersion:
                    pass
        root.append(version or "")
    return sha256("\x00".join(root).encode()).hexdigest()


SEMVER = re.compile(r"^v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")


def semver(value):
    match = SEMVER.fullmatch(value)
    if not match:
        raise ValueError("Not a semantic version")
    pre = match[4]
    if pre and any(not label or (label.isdigit() and len(label) > 1 and label.startswith("0")) for label in pre.split(".")):
        raise ValueError("Not a semantic version")
    labels = tuple((0, int(label)) if label.isascii() and label.isdigit() else (1, label)
                   for label in pre.split(".")) if pre else ()
    return (int(match[1]), int(match[2]), int(match[3]), pre is None, labels)


def compare_versions(ecosystem, left, right):
    if left == right:
        return 0
    if ecosystem == "deb":
        dpkg = shutil.which("dpkg")
        if not dpkg:
            return None
        for operator, result in (("lt", -1), ("gt", 1), ("eq", 0)):
            completed = subprocess.run([dpkg, "--compare-versions", left, operator, right],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       env={"PATH": "/usr/bin:/bin"}, timeout=3, check=False)
            if completed.returncode == 0:
                return result
            if completed.returncode > 1:
                return None
        return None
    comparator = {"pypi": Version, "npm": semver, "golang": semver, "cargo": semver}.get(ecosystem)
    if comparator is None:
        return None
    try:
        a, b = comparator(left), comparator(right)
    except (InvalidVersion, ValueError):
        return None
    return (a > b) - (a < b)
