import json
import os
import select
import socket
import socketserver
import threading
from contextlib import contextmanager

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


def scanner_cache_dirs():
    from pathlib import Path
    cache = Path(get_settings().storage_root).resolve() / "intelligence-cache"
    return cache / "grype", cache / "trivy"


def scan_sbom(path, workdir, cancel, *, grype_required=False):
    settings = get_settings()
    grype_cache, trivy_cache = scanner_cache_dirs()
    grype_cache.mkdir(parents=True, exist_ok=True)
    trivy_cache.mkdir(parents=True, exist_ok=True)
    results, errors = {}, {}
    commands = {
        "grype": ([settings.grype_bin, f"sbom:{path}", "-o", "json"],
                  {"GRYPE_DB_CACHE_DIR": str(grype_cache), "GRYPE_CHECK_FOR_APP_UPDATE": "false"}),
        "trivy": ([settings.trivy_bin, "--cache-dir", str(trivy_cache), "sbom", "--format", "json",
                   "--scanners", "vuln", "--offline-scan", str(path)], {"TRIVY_DISABLE_VEX_NOTICE": "true"}),
    }
    for name, (command, env) in commands.items():
        try:
            with connect_proxy({"grype.anchore.io", "ghcr.io", "mirror.gcr.io", "pkg-containers.githubusercontent.com",
                                "toolbox-data.anchore.io", "storage.googleapis.com", "release-assets.githubusercontent.com"}) as proxy:
                results[name] = json.loads(scanner(command, workdir, cancel=cancel, environment={**proxy, **env}))
        except (RuntimeError, ValueError) as error:
            errors[name] = str(error)
    if grype_required and not results:
        raise RuntimeError(f"No vulnerability scanner completed: {errors}")
    return results, errors
