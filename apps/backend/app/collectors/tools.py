import json
import os
import select
import socket
import socketserver
import subprocess
import threading
from contextlib import contextmanager
from pathlib import Path

from app.collectors.registry import PLATFORM, verify_image_manifests
from app.collectors.security import IMAGE_HOSTS, git_target, image_target, public_addresses, scanner
from app.core.config import get_settings


@contextmanager
def connect_proxy(allowed_hosts, byte_limit=12 * 1024**3):
    """Allow HTTPS tunnels only to configured hosts, connected by validated IP."""
    capacity = threading.BoundedSemaphore(16)
    counter = threading.Lock()
    transferred = 0

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            if capacity.acquire(blocking=False):
                try:
                    self.tunnel()
                finally:
                    capacity.release()

        def tunnel(self):
            nonlocal transferred
            self.request.settimeout(15)
            line = self.rfile.readline(4097).decode("ascii", errors="replace").split()
            if len(line) != 3 or line[0] != "CONNECT" or line[2] not in {"HTTP/1.0", "HTTP/1.1"}:
                return
            host, separator, port = line[1].partition(":")
            if not separator or port != "443" or host not in allowed_hosts:
                self.wfile.write(b"HTTP/1.1 403 Forbidden\r\n\r\n")
                return
            for _ in range(40):
                header = self.rfile.readline(4097)
                if header == b"\r\n":
                    break
                if not header or len(header) > 4096:
                    return
            else:
                return
            try:
                addresses = public_addresses(host)
                remote = None
                for address in addresses:
                    try:
                        remote = socket.create_connection((address, 443), timeout=8)
                        break
                    except OSError:
                        continue
                if remote is None:
                    return
                with remote:
                    self.wfile.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                    while ready := select.select([self.request, remote], [], [], 20)[0]:
                        for client in ready:
                            data = client.recv(65536)
                            if not data:
                                return
                            with counter:
                                transferred += len(data)
                                if transferred > byte_limit:
                                    return
                            (remote if client is self.request else self.request).sendall(data)
            except (OSError, ValueError):
                return

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler) as server:
        server.daemon_threads = True
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            proxy = f"http://127.0.0.1:{server.server_address[1]}"
            yield {"HTTPS_PROXY": proxy, "HTTP_PROXY": proxy, "ALL_PROXY": proxy}
        finally:
            server.shutdown()
            worker.join()


def clone_repository(url, workdir, cancel):
    host = git_target(url)
    addresses = public_addresses(host)
    resolution = ",".join(f"[{address}]" if ":" in address else address for address in addresses)
    repo = workdir / "repository.git"
    archive = workdir / "checkout.zip"
    git = ["git", "-c", "core.hooksPath=/dev/null", "-c", "protocol.allow=never",
           "-c", "protocol.https.allow=always", "-c", "http.followRedirects=false",
           "-c", f"http.curloptResolve={host}:443:{resolution}"]
    env = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0", "GIT_TEMPLATE_DIR": "/dev/null"}
    auth_key = "GIT_IMPORT_AUTH_" + host.upper().replace(".", "_").replace("-", "_")
    auth = os.getenv(auth_key)
    with connect_proxy({host}, get_settings().max_upload_mb * 1024**2) as proxy:
        clone_env = {**env, **proxy}
        if auth:
            clone_env.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"http.https://{host}/.extraHeader",
                              "GIT_CONFIG_VALUE_0": f"Authorization: {auth}"})
        scanner([*git, "-c", f"http.proxy={proxy['HTTPS_PROXY']}", "clone", "--bare", "--depth=1",
                 "--no-tags", "--template=", "--", url, str(repo)], workdir, environment=clone_env, cancel=cancel)
    scanner([*git, "-C", str(repo), "archive", "--format=zip", "--output", str(archive), "HEAD"],
            workdir, environment=env, cancel=cancel)
    return archive


def syft_sbom(target, workdir, cancel, *, image=False):
    tool = get_settings().syft_bin
    env = {"SYFT_CHECK_FOR_APP_UPDATE": "false"}
    image_limit = get_settings().max_archive_expanded_mb * 1024**2
    with connect_proxy(IMAGE_HOSTS if image else set(), image_limit) as proxy:
        flags = []
        if image:
            reference = image_target(target)
            verify_image_manifests(reference, proxy["HTTPS_PROXY"])
            source = f"registry:{reference}"
            flags = ["--platform", PLATFORM]
        else:
            source = f"dir:{target}"
        raw = scanner([tool, "scan", source, *flags, "-o", "cyclonedx-json"], workdir, cancel=cancel,
                      environment={**env, **proxy})
    return raw, json.loads(raw)


SCANNER_HOSTS = {
    "grype.anchore.io", "toolbox-data.anchore.io", "ghcr.io", "mirror.gcr.io",
    "pkg-containers.githubusercontent.com", "storage.googleapis.com", "release-assets.githubusercontent.com",
}
SCANNER_FAILURES = (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired)


def scanner_cache_dirs():
    cache = Path(os.getenv("XDG_CACHE_HOME") or Path.home() / ".cache")
    return (Path(os.getenv("GRYPE_DB_CACHE_DIR") or cache / "grype" / "db").resolve(),
            Path(os.getenv("TRIVY_CACHE_DIR") or cache / "trivy").resolve())


def grype_environment(cache):
    return {"GRYPE_DB_CACHE_DIR": str(cache), "GRYPE_CHECK_FOR_APP_UPDATE": "false",
            "GRYPE_DB_AUTO_UPDATE": "false"}


def grype_db_status(cache, workdir, cancel=None):
    tool = get_settings().grype_bin
    try:
        result = json.loads(scanner([tool, "db", "status", "-o", "json"], workdir,
                                    cancel=cancel, environment=grype_environment(cache)))
    except SCANNER_FAILURES:
        return None
    return result if isinstance(result, dict) and result.get("valid") is True else None


def update_grype_db(cache, workdir, proxy, cancel=None):
    tool = get_settings().grype_bin
    cache.mkdir(parents=True, exist_ok=True)
    try:
        scanner([tool, "db", "update"], workdir, cancel=cancel,
                environment={**proxy, **grype_environment(cache)})
    except SCANNER_FAILURES as error:
        raise RuntimeError(f"Grype vulnerability database update failed: {error}") from error
    result = grype_db_status(cache, workdir, cancel)
    if result is None:
        raise RuntimeError("Grype vulnerability database is unavailable after update")
    return result


def trivy_db_available(cache):
    try:
        database = cache / "db" / "trivy.db"
        with (cache / "db" / "metadata.json").open() as stream:
            metadata = json.load(stream)
        return (database.is_file() and database.stat().st_size > 0
                and isinstance(metadata, dict) and metadata.get("Version") == 2)
    except (OSError, ValueError):
        return False


def trivy_environment():
    return {"TRIVY_DISABLE_VEX_NOTICE": "true", "TRIVY_SKIP_VERSION_CHECK": "true"}


def ensure_trivy_db(command, cache, workdir, proxy, cancel):
    if trivy_db_available(cache):
        return
    cache.mkdir(parents=True, exist_ok=True)
    try:
        scanner([*command, "image", "--download-db-only"], workdir, cancel=cancel,
                environment={**proxy, **trivy_environment()})
    except SCANNER_FAILURES as error:
        raise RuntimeError(f"Trivy vulnerability database update failed: {error}") from error
    if not trivy_db_available(cache):
        raise RuntimeError("Trivy vulnerability database is unavailable after update")


def scan_grype(path, cache, workdir, proxy, cancel):
    if grype_db_status(cache, workdir, cancel) is None:
        update_grype_db(cache, workdir, proxy, cancel)
    raw = scanner([get_settings().grype_bin, f"sbom:{path}", "-o", "json"], workdir,
                  cancel=cancel, environment={**proxy, **grype_environment(cache)})
    result = json.loads(raw)
    if not isinstance(result, dict) or not isinstance(result.get("matches"), list):
        raise ValueError("Grype returned an invalid vulnerability report")
    return result


def scan_trivy(path, cache, workdir, proxy, cancel):
    command = [get_settings().trivy_bin, "--cache-dir", str(cache)]
    ensure_trivy_db(command, cache, workdir, proxy, cancel)
    raw = scanner([*command, "sbom", "--format", "json", "--scanners", "vuln", "--offline-scan",
                   "--skip-db-update", str(path)], workdir, cancel=cancel,
                  environment={**proxy, **trivy_environment()})
    result = json.loads(raw)
    if (not isinstance(result, dict) or not isinstance(result.get("SchemaVersion"), int)
            or not isinstance(result.get("Results", []), list)):
        raise ValueError("Trivy returned an invalid vulnerability report")
    return result


def scan_sbom(path, workdir, cancel):
    grype_cache, trivy_cache = scanner_cache_dirs()
    results, errors = {}, {}
    with connect_proxy(SCANNER_HOSTS) as proxy:
        for name, scan, cache in (("grype", scan_grype, grype_cache), ("trivy", scan_trivy, trivy_cache)):
            try:
                results[name] = scan(path, cache, workdir, proxy, cancel)
            except SCANNER_FAILURES as error:
                errors[name] = str(error)
    return results, errors
