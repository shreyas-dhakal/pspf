import hashlib
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from app.core.config import get_settings
from app.models import SourceFreshness


def retryable(error):
    return isinstance(error, httpx.TransportError) or (
        isinstance(error, httpx.HTTPStatusError) and
        (error.response.status_code in {408, 429} or error.response.status_code >= 500)
    )


@retry(retry=retry_if_exception(retryable), stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=12), reraise=True)
def fetch(url, *, payload=None, headers=None, max_size=64 * 1024**2, redirect_hosts=()):
    method = "POST" if payload is not None else "GET"
    options = {"json": payload} if payload is not None else {}
    with httpx.Client(timeout=25, trust_env=False, follow_redirects=False) as client:
        for _ in range(5):
            with client.stream(method, url, headers=headers, **options) as response:
                if response.is_redirect and redirect_hosts and method == "GET" and not headers:
                    target = response.next_request.url
                    destination = urlsplit(str(target))
                    if destination.scheme != "https" or destination.netloc not in redirect_hosts:
                        raise ValueError("Unexpected intelligence source redirect")
                    url = target
                    continue
                response.raise_for_status()
                result = bytearray()
                for part in response.iter_bytes():
                    result.extend(part)
                    if len(result) > max_size:
                        raise ValueError("Intelligence source response exceeds limit")
                return bytes(result)
    raise ValueError("Intelligence source exceeded redirect limit")


def freshness(db, key):
    from sqlalchemy import text
    if db.bind.dialect.name == "postgresql":
        db.execute(text("select pg_advisory_xact_lock(hashtext(:key))"), {"key": f"discovery-source:{key}"})
    row = db.scalar(select(SourceFreshness).where(SourceFreshness.source == key))
    if not row:
        row = SourceFreshness(source=key)
        db.add(row)
    return row


def lifecycle_data(db, slug=None, *, refresh=False):
    import json

    suffix = hashlib.sha256(slug.encode()).hexdigest()[:24] if slug else "catalog"
    row = freshness(db, f"eol:{suffix}")
    now = datetime.now(UTC)
    data = (row.detail or {}).get("payload")
    if data is not None and row.last_success_at and not refresh and now - row.last_success_at < timedelta(hours=24):
        return data, row.last_success_at
    prefix = get_settings().endoflife_api_base.rstrip("/")
    use_v1 = prefix in {"https://endoflife.date/api", "https://endoflife.date/api/v1"} or prefix.endswith("/v1")
    if not slug:
        url = f"{prefix.removesuffix('/v1')}/v1/products/" if use_v1 else f"{prefix}/all.json"
    else:
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,127}", slug):
            raise ValueError("Invalid lifecycle product")
        url = f"{prefix.removesuffix('/v1')}/v1/products/{slug}/" if use_v1 else f"{prefix}/{slug}.json"
    row.last_attempt_at = now
    try:
        content = json.loads(fetch(url))
        data = content["result"] if use_v1 else content
    except (httpx.HTTPError, ValueError, KeyError) as error:
        row.status = "error"
        row.detail = {**(row.detail or {}), "error": type(error).__name__}
        if data is None:
            return None, None
        return data, row.last_success_at
    row.status = "fresh"
    row.last_success_at = now
    row.detail = {"payload": data, "slug": slug, "source": url}
    return data, now
