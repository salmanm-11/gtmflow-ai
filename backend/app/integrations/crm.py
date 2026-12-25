"""CRM adapters: the real HubSpot client and a database-backed mock with the same interface."""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import IntegrationError, IntegrationNotConfigured
from app.models import MockCrmRecord
from app.utils.retry import with_retry

OBJECT_TYPES = ("companies", "contacts", "deals")
# HubSpot names the "last modified" property differently for contacts.
MODIFIED = {"contacts": "lastmodifieddate", "companies": "hs_lastmodifieddate", "deals": "hs_lastmodifieddate"}


@dataclass
class CrmRecord:
    id: str
    properties: dict[str, Any]
    modified_at: datetime


class CrmAdapter(Protocol):
    mode: str

    def test(self) -> str: ...
    def modified_since(self, kind: str, since: datetime | None, props: list[str]) -> Iterator[CrmRecord]: ...
    def get(self, kind: str, record_id: str, props: list[str]) -> CrmRecord | None: ...
    def find(self, kind: str, prop: str, value: str, props: list[str]) -> CrmRecord | None: ...
    def create(self, kind: str, properties: dict[str, Any]) -> str: ...
    def update(self, kind: str, record_id: str, properties: dict[str, Any]) -> None: ...


class HubSpotAdapter:
    mode = "live"

    def __init__(self, transport: httpx.BaseTransport | None = None):
        s = get_settings()
        if not s.hubspot_access_token:
            raise IntegrationNotConfigured("HUBSPOT_ACCESS_TOKEN is not set", provider="hubspot")
        self.base = f"/crm/objects/{s.hubspot_api_version}"
        self.http = httpx.Client(base_url=s.hubspot_base_url, timeout=20, transport=transport,
                                 headers={"Authorization": f"Bearer {s.hubspot_access_token}"})

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any] | None:
        def once() -> dict[str, Any] | None:
            try:
                response = self.http.request(method, self.base + path, **kwargs)
            except httpx.HTTPError as exc:
                raise IntegrationError(f"HubSpot is unreachable ({type(exc).__name__})", retryable=True,
                                       provider="hubspot") from exc
            status = response.status_code
            if status == 404:
                return None
            if status < 300:
                return response.json() if response.content else {}
            if status in (401, 403):
                raise IntegrationError("HubSpot rejected the access token or its scopes", provider="hubspot",
                                       code="crm_auth_failed")
            after = response.headers.get("retry-after", "")
            try:
                message = str(response.json().get("message", ""))[:300]
            except ValueError:
                message = ""
            raise IntegrationError(f"HubSpot returned HTTP {status}. {message}".strip(), provider="hubspot",
                                   retryable=status == 429 or status >= 500,
                                   retry_after=float(after) if after.isdigit() else None,
                                   code="crm_rate_limited" if status == 429 else "crm_error")

        return with_retry(once, attempts=4, base=0.5)

    @staticmethod
    def _record(raw: dict[str, Any]) -> CrmRecord:
        return CrmRecord(str(raw["id"]), raw.get("properties", {}),
                         datetime.fromisoformat(raw["updatedAt"].replace("Z", "+00:00")))

    def test(self) -> str:
        self._request("GET", "/contacts", params={"limit": 1})
        return "HubSpot accepted the access token"

    def modified_since(self, kind: str, since: datetime | None, props: list[str]) -> Iterator[CrmRecord]:
        """Search results are capped at 10,000, so page by time window as well as by cursor."""
        floor, seen = since, set()
        while True:
            after, count, last = None, 0, None
            while True:
                body: dict[str, Any] = {"limit": 100, "properties": props,
                                        "sorts": [{"propertyName": MODIFIED[kind], "direction": "ASCENDING"}]}
                if floor:
                    body["filterGroups"] = [{"filters": [{"propertyName": MODIFIED[kind], "operator": "GTE",
                                                          "value": str(int(floor.timestamp() * 1000))}]}]
                if after:
                    body["after"] = after
                page = self._request("POST", f"/{kind}/search", json=body) or {}
                for raw in page.get("results", []):
                    record = self._record(raw)
                    count, last = count + 1, record.modified_at
                    if (key := (record.id, record.modified_at)) not in seen:
                        seen.add(key)
                        yield record
                after = page.get("paging", {}).get("next", {}).get("after")
                if not after or count >= 9900:
                    break
            if not after or last is None or last == floor:
                return
            floor = last

    def get(self, kind: str, record_id: str, props: list[str]) -> CrmRecord | None:
        raw = self._request("GET", f"/{kind}/{record_id}", params={"properties": ",".join(props)})
        return self._record(raw) if raw else None

    def find(self, kind: str, prop: str, value: str, props: list[str]) -> CrmRecord | None:
        page = self._request("POST", f"/{kind}/search", json={
            "limit": 1, "properties": props,
            "filterGroups": [{"filters": [{"propertyName": prop, "operator": "EQ", "value": value}]}]}) or {}
        results = page.get("results", [])
        return self._record(results[0]) if results else None

    def create(self, kind: str, properties: dict[str, Any]) -> str:
        raw = self._request("POST", f"/{kind}", json={"properties": properties})
        if not raw:
            raise IntegrationError("HubSpot did not return the created record", provider="hubspot")
        return str(raw["id"])

    def update(self, kind: str, record_id: str, properties: dict[str, Any]) -> None:
        if self._request("PATCH", f"/{kind}/{record_id}", json={"properties": properties}) is None:
            raise IntegrationError("The HubSpot record no longer exists", provider="hubspot", code="crm_not_found")


class MockCrmAdapter:
    """Demo CRM stored in PostgreSQL. It never contacts HubSpot."""

    mode = "demo"

    def __init__(self, db: Session, workspace_id: uuid.UUID):
        self.db, self.ws = db, workspace_id

    def _query(self, kind: str) -> Any:
        return select(MockCrmRecord).where(MockCrmRecord.workspace_id == self.ws, MockCrmRecord.object_type == kind)

    @staticmethod
    def _record(row: MockCrmRecord) -> CrmRecord:
        return CrmRecord(row.external_id, dict(row.properties), row.modified_at)

    def test(self) -> str:
        return "The demo CRM is available. No data leaves this application."

    def modified_since(self, kind: str, since: datetime | None, props: list[str]) -> Iterator[CrmRecord]:
        query = self._query(kind).order_by(MockCrmRecord.modified_at)
        if since:
            query = query.where(MockCrmRecord.modified_at >= since)
        yield from [self._record(r) for r in self.db.scalars(query)]

    def get(self, kind: str, record_id: str, props: list[str]) -> CrmRecord | None:
        row = self.db.scalar(self._query(kind).where(MockCrmRecord.external_id == record_id))
        return self._record(row) if row else None

    def find(self, kind: str, prop: str, value: str, props: list[str]) -> CrmRecord | None:
        row = self.db.scalar(self._query(kind).where(MockCrmRecord.properties[prop].astext == value).limit(1))
        return self._record(row) if row else None

    def create(self, kind: str, properties: dict[str, Any]) -> str:
        record_id = f"demo-{uuid.uuid4().hex[:12]}"
        self.db.add(MockCrmRecord(workspace_id=self.ws, object_type=kind, external_id=record_id,
                                  properties=properties, modified_at=datetime.now(UTC)))
        self.db.flush()
        return record_id

    def update(self, kind: str, record_id: str, properties: dict[str, Any]) -> None:
        row = self.db.scalar(self._query(kind).where(MockCrmRecord.external_id == record_id))
        if not row:
            raise IntegrationError("The demo CRM record no longer exists", provider="hubspot", code="crm_not_found")
        row.properties = row.properties | properties
        row.modified_at = datetime.now(UTC)
        self.db.flush()
