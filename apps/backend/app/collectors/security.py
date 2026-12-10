import ipaddress
import os
import re
import selectors
import shutil
import signal
import socket
import stat
import subprocess
import sys
import time
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from zipfile import ZipFile

from app.core.config import get_settings

OUTPUT_LIMIT = 32 * 1024 * 1024
IMAGE_HOSTS = {"registry-1.docker.io", "auth.docker.io", "production.cloudflare.docker.com",
               "production.cloudfront.docker.com", "index.docker.io"}


def public_addresses(host):
    records = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    addresses = sorted({record[4][0] for record in records})
    for value in addresses:
        address = ipaddress.ip_address(value)
        if not address.is_global or address.is_multicast or address.is_reserved or getattr(address, "ipv4_mapped", None):
            raise ValueError("Remote host must resolve only to public unicast addresses")
    if not addresses:
        raise ValueError("Remote host has no public addresses")
    return addresses


def git_target(url):
    parsed = urlsplit(url)
    hosts = {host.strip().lower() for host in get_settings().git_import_allowed_hosts.split(",")}
    if (parsed.scheme != "https" or parsed.netloc.lower() not in hosts or not parsed.hostname
            or not re.fullmatch(r"/[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)+/?", parsed.path)
            or any(part in {".", ".."} for part in parsed.path.split("/")) or parsed.query or parsed.fragment):
        raise ValueError("Git imports require an allow-listed HTTPS repository URL")
    return parsed.hostname


def image_target(image):
    if not re.fullmatch(r"(?:docker\.io/)?[a-z0-9][a-z0-9_.-]*(?:/[a-z0-9][a-z0-9_.-]*)?"
                        r"@sha256:[0-9a-f]{64}", image):
        raise ValueError("Use a Docker Hub repository pinned to a SHA-256 digest")
    repository = image.removeprefix("docker.io/")
    return "docker.io/" + (repository if "/" in repository else f"library/{repository}")


def extract_repository(archive, destination):
    settings = get_settings()
    expanded_limit = settings.max_archive_expanded_mb * 1024**2
    with ZipFile(archive) as source:
        members = source.infolist()
        if len(members) > settings.max_archive_files or sum(item.file_size for item in members) > expanded_limit:
            raise ValueError("Archive exceeds file count or expansion limit")
        paths = {}
        for item in members:
            raw = item.orig_filename.rstrip("/")
            path = PurePosixPath(raw)
            mode = stat.S_IFMT(item.external_attr >> 16)
            if (not raw or "\x00" in raw or "\\" in raw or ":" in raw or path.is_absolute()
                    or any(part in {"", ".", "..", ".git"} for part in raw.split("/"))
                    or mode not in {0, stat.S_IFREG, stat.S_IFDIR} or item.flag_bits & 1):
                raise ValueError("Unsafe ZIP entry")
            if item.file_size > 100 * max(item.compress_size, 1):
                raise ValueError("ZIP compression ratio exceeds limit")
            key = raw.casefold()
            if key in paths:
                raise ValueError("Duplicate ZIP path")
            paths[key] = item.is_dir()
        if any(not paths[str(parent)] for name in paths for parent in PurePosixPath(name).parents if str(parent) in paths):
            raise ValueError("ZIP file conflicts with directory")
        written = 0
        for item in members:
            path = destination / item.filename
            if item.is_dir():
                path.mkdir(parents=True, exist_ok=True)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            with source.open(item) as incoming, path.open("xb") as output:
                while chunk := incoming.read(1024 * 1024):
                    written += len(chunk)
                    if written > expanded_limit:
                        raise ValueError("ZIP expansion exceeds limit")
                    output.write(chunk)


def scanner(command, workdir, *, environment=None, cancel=None, output_limit=OUTPUT_LIMIT):
    executable = shutil.which(command[0])
    if not executable:
        raise RuntimeError(f"Required executable is unavailable: {command[0]}")
    timeout = get_settings().scanner_timeout_seconds
    env = {"PATH": "/usr/bin:/bin", "HOME": str(workdir), "TMPDIR": str(workdir),
           "LANG": "C.UTF-8", "XDG_CACHE_HOME": str(workdir), "GOMAXPROCS": "2", "GOMEMLIMIT": "700MiB"}
    env.update(environment or {})
    process = subprocess.Popen(
        [sys.executable, str(Path(__file__).with_name("limits.py")), str(timeout), executable, *command[1:]],
        cwd=workdir, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL, start_new_session=True,
    )
    captured = bytearray()
    error_bytes = 0
    deadline = time.monotonic() + timeout
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ, True)
            selector.register(process.stderr, selectors.EVENT_READ, False)
            while selector.get_map():
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"{command[0]} timed out")
                if cancel:
                    cancel()
                for key, _ in selector.select(timeout=0.5):
                    data = os.read(key.fd, 65536)
                    if not data:
                        selector.unregister(key.fileobj)
                    elif key.data:
                        captured.extend(data)
                    else:
                        error_bytes += len(data)
                    if len(captured) + error_bytes > output_limit:
                        raise RuntimeError(f"{command[0]} exceeded output limit")
        remaining = max(0.1, deadline - time.monotonic())
        if process.wait(timeout=remaining):
            raise RuntimeError(f"{command[0]} exited with status {process.returncode}")
        return bytes(captured)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
        process.stdout.close()
        process.stderr.close()
