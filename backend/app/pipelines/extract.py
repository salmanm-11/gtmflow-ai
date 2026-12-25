"""Extractors: every source yields plain row dictionaries."""

import io
import ipaddress
import json
import socket
from collections.abc import Callable
from functools import partial
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
import pandas as pd

from app.core.config import get_settings
from app.core.errors import IntegrationError, Invalid
from app.utils.retry import with_retry

Row = dict[str, Any]


def read_csv(content: bytes) -> list[Row]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")
    if "\x00" in text or not text.strip():
        raise Invalid("The file is empty or is not a text CSV file")
    try:
        frame = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False,
                            sep=None, engine="python", skipinitialspace=True)
    except Exception as exc:
        raise Invalid(f"The CSV could not be parsed: {exc}") from exc
    return _bounded([{str(k): v for k, v in r.items()} for r in frame.to_dict("records")])


def read_json(content: bytes) -> list[Row]:
    try:
        data = json.loads(content)
    except ValueError as exc:
        raise Invalid(f"The JSON could not be parsed: {exc}") from exc
    return _bounded(rows_from_json(data))


def rows_from_json(data: Any) -> list[Row]:
    if isinstance(data, dict):
        data = next((data[k] for k in ("leads", "data", "results", "items") if k in data), [data])
    if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        raise Invalid("JSON must be a list of objects, or an object with a 'leads' list")
    return data


def _bounded(rows: list[Row]) -> list[Row]:
    limit = get_settings().max_import_rows
    if not rows:
        raise Invalid("The file contains no records")
    if len(rows) > limit:
        raise Invalid(f"The file has {len(rows)} records; the limit is {limit}")
    return rows


def assert_public_url(url: str) -> None:
    """Block SSRF: https only, and every resolved address must be publicly routable."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username:
        raise Invalid("Only https:// URLs without credentials are allowed")
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError) as exc:
        raise Invalid(f"Host could not be resolved: {parts.hostname}") from exc
    if not all(ipaddress.ip_address(info[4][0]).is_global for info in infos):
        raise Invalid("URLs that resolve to private or reserved addresses are not allowed")


def fetch_rest(
    url: str, *, since: str | None = None, since_param: str = "updated_since", max_pages: int = 50,
    transport: httpx.BaseTransport | None = None,
    check_url: Callable[[str], None] = assert_public_url,
) -> list[Row]:
    """Read a paginated REST source, following `next` links with incremental extraction."""
    rows: list[Row] = []
    next_url: str | None = url
    params = {since_param: since} if since else None
    with httpx.Client(timeout=20, transport=transport, follow_redirects=False) as http:
        for _ in range(max_pages):
            if not next_url:
                break
            check_url(next_url)
            payload: Any = with_retry(partial(_get_json, http, next_url, params))
            rows.extend(rows_from_json(payload))
            link = payload.get("next") if isinstance(payload, dict) else None
            next_url, params = (urljoin(url, link) if isinstance(link, str) and link else None), None
            if next_url and urlsplit(next_url).hostname != urlsplit(url).hostname:
                raise Invalid("Pagination link points to a different host")
            if len(rows) > get_settings().max_import_rows:
                raise Invalid("The REST source returned more records than allowed")
    return rows


def _get_json(http: httpx.Client, url: str, params: dict[str, str] | None) -> Any:
    try:
        response = http.get(url, params=params, headers={"Accept": "application/json"})
    except httpx.HTTPError as exc:
        raise IntegrationError(f"REST source unreachable: {type(exc).__name__}", retryable=True) from exc
    if response.status_code != 200:
        retry_after = response.headers.get("retry-after", "")
        raise IntegrationError(
            f"REST source returned HTTP {response.status_code}",
            retryable=response.status_code == 429 or response.status_code >= 500,
            retry_after=float(retry_after) if retry_after.isdigit() else None)
    try:
        return response.json()
    except ValueError as exc:
        raise IntegrationError("REST source did not return JSON") from exc
