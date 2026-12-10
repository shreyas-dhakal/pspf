"""Validate pinned Docker Hub manifests before handing them to Syft."""
import hashlib
import json
import re

import httpx

from app.core.config import get_settings

REGISTRY = "https://registry-1.docker.io"
AUTH = "https://auth.docker.io/token"
MANIFEST_TYPES = ("application/vnd.oci.image.manifest.v1+json", "application/vnd.docker.distribution.manifest.v2+json")
INDEX_TYPES = ("application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json")
LAYERS = {"application/vnd.oci.image.layer.v1.tar", "application/vnd.oci.image.layer.v1.tar+gzip",
          "application/vnd.oci.image.layer.v1.tar+zstd", "application/vnd.docker.image.rootfs.diff.tar.gzip"}
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
PLATFORM = "linux/amd64"


def bounded_get(client, url, **options):
    with client.stream("GET", url, **options) as response:
        response.raise_for_status()
        body = bytearray()
        for chunk in response.iter_bytes():
            body.extend(chunk)
            if len(body) > 8 * 1024**2:
                raise ValueError("Image registry metadata exceeds limit")
    return bytes(body)


def validate_descriptors(manifest):
    layers = manifest.get("layers")
    config = manifest.get("config")
    settings = get_settings()
    if not isinstance(layers, list) or len(layers) > min(1000, settings.max_archive_files) or not isinstance(config, dict):
        raise ValueError("Unsupported image manifest")
    for descriptor in [config, *layers]:
        if (not isinstance(descriptor, dict) or descriptor.get("urls")
                or not DIGEST.fullmatch(descriptor.get("digest") or "")
                or type(descriptor.get("size")) is not int or descriptor["size"] < 0):
            raise ValueError("Image descriptor must use a registry digest and a bounded size")
    if any(layer.get("mediaType") not in LAYERS for layer in layers):
        raise ValueError("Foreign image layers are excluded")
    if config["size"] + sum(layer["size"] for layer in layers) > settings.max_archive_expanded_mb * 1024**2:
        raise ValueError("Image layers exceed configured size limit")


def verify_image_manifests(image, proxy):
    repository, digest = image.removeprefix("docker.io/").split("@", 1)
    with httpx.Client(proxy=proxy, timeout=20, trust_env=False, follow_redirects=False) as client:
        token = json.loads(bounded_get(client, AUTH, params={
            "service": "registry.docker.io", "scope": f"repository:{repository}:pull"}))["token"]
        headers = {"Authorization": f"Bearer {token}", "Accept": ", ".join((*MANIFEST_TYPES, *INDEX_TYPES))}

        def manifest(reference):
            body = bounded_get(client, f"{REGISTRY}/v2/{repository}/manifests/{reference}", headers=headers)
            if "sha256:" + hashlib.sha256(body).hexdigest() != reference:
                raise ValueError("Image manifest failed its digest check")
            return json.loads(body)

        root = manifest(digest)
        if root.get("mediaType") in INDEX_TYPES:
            candidates = [item for item in root.get("manifests", []) if
                          (item.get("platform") or {}).get("os") == "linux" and
                          (item.get("platform") or {}).get("architecture") == "amd64"]
            if not candidates or len(candidates) > 16:
                raise ValueError("Image index must contain a supported linux/amd64 manifest")
            for descriptor in candidates:
                if descriptor.get("urls") or not DIGEST.fullmatch(descriptor.get("digest") or ""):
                    raise ValueError("Image manifest must come from the authorised registry")
                child = manifest(descriptor["digest"])
                if child.get("mediaType") not in MANIFEST_TYPES:
                    raise ValueError("Unsupported nested image manifest")
                validate_descriptors(child)
        elif root.get("mediaType") in MANIFEST_TYPES:
            validate_descriptors(root)
        else:
            raise ValueError("Unsupported image manifest media type")
