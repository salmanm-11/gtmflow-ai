"""Transform: map headers, normalise, validate, score quality and de-duplicate rows."""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from rapidfuzz import fuzz

from app.core.constants import REVENUE_RANGES
from app.utils import normalize as n

FUZZY_THRESHOLD = 92
_ALIASES = {
    "first_name": {"firstname", "first", "givenname", "fname"},
    "last_name": {"lastname", "last", "surname", "familyname", "lname"},
    "full_name": {"fullname", "name", "contactname", "contact"},
    "email": {"emailaddress", "businessemail", "workemail", "mail"},
    "phone": {"phonenumber", "mobile", "telephone", "tel", "mobilephone"},
    "job_title": {"title", "jobtitle", "designation", "position", "role"},
    "company_name": {"company", "companyname", "organization", "organisation", "account", "accountname"},
    "website": {"companywebsite", "url", "domain", "web", "site"},
    "industry": {"sector", "vertical"},
    "company_size": {"employees", "employeecount", "numberofemployees", "headcount", "size", "companysize"},
    "location": {"country", "region", "geography"},
    "annual_revenue_range": {"revenue", "annualrevenue", "revenuerange", "annualrevenuerange"},
    "source": {"leadsource"},
    "source_ref": {"id", "externalid", "sourceid", "recordid"},
    "notes": {"note", "comments", "comment", "description"},
}
_LOOKUP = {alias: name for name, aliases in _ALIASES.items() for alias in aliases | {name.replace("_", "")}}
_QUALITY = {
    "email": 20, "company_name": 15, "first_name": 10, "last_name": 5, "job_title": 12,
    "phone": 8, "website": 10, "industry": 8, "company_size": 7, "location": 5,
}
_LIMITS = {"first_name": 100, "last_name": 100, "job_title": 160, "company_name": 200,
           "industry": 80, "location": 120, "website": 255, "source_ref": 200}


@dataclass
class RowIssue:
    row_number: int
    kind: str
    reasons: list[str]
    raw: dict[str, Any]


@dataclass
class TransformResult:
    records: list[dict[str, Any]] = field(default_factory=list)
    issues: list[RowIssue] = field(default_factory=list)

    def count(self, *kinds: str) -> int:
        return sum(i.kind in kinds for i in self.issues)


def map_headers(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in row.items():
        name = _LOOKUP.get(re.sub(r"[^a-z0-9]", "", str(key).lower()))
        if name and n.clean(value) is not None:
            out.setdefault(name, value)
    return out


def quality_score(record: dict[str, Any]) -> int:
    return sum(points for name, points in _QUALITY.items() if record.get(name))


def normalize_record(row: dict[str, Any], default_source: str) -> tuple[dict[str, Any], list[str]]:
    """Return the canonical record and the list of reasons it must be rejected."""
    raw = map_headers(row)
    first, last = n.person_name(raw.get("first_name")), n.person_name(raw.get("last_name"))
    if not first and (full := n.person_name(raw.get("full_name"))):
        first, _, rest = full.partition(" ")
        last = last or rest or None
    email = n.normalize_email(raw.get("email"))
    company = n.clean_company(raw.get("company_name"))
    revenue = n.clean(raw.get("annual_revenue_range"))
    website = n.normalize_domain(raw.get("website"))
    record: dict[str, Any] = {
        "first_name": first, "last_name": last or "", "email": email, "company_name": company,
        "job_title": n.clean(raw.get("job_title")), "phone": n.normalize_phone(raw.get("phone")),
        "website": website, "industry": n.normalize_industry(raw.get("industry")),
        "company_size": n.normalize_size(raw.get("company_size")),
        "location": n.normalize_country(raw.get("location")),
        "annual_revenue_range": revenue if revenue in REVENUE_RANGES else None,
        "source": default_source, "source_ref": n.clean(raw.get("source_ref")),
        "notes": n.clean(raw.get("notes")),
        "domain": n.company_domain(raw.get("website"), email), "company_key": n.company_key(company),
    }
    reasons = []
    if not email:
        reasons.append("Invalid email address" if raw.get("email") else "Email is missing")
    if not first:
        reasons.append("First name is missing")
    if not company or not record["company_key"]:
        reasons.append("Company name is missing")
    reasons += [f"{k} is longer than {limit} characters" for k, limit in _LIMITS.items()
                if len(record.get(k) or "") > limit]
    record["data_quality"] = quality_score(record)
    return record, reasons


def is_same_person(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Fuzzy match on the full name. Callers only compare people at the same company."""
    name_a = f"{a['first_name']} {a['last_name']}".strip().lower()
    name_b = f"{b['first_name']} {b['last_name']}".strip().lower()
    if " " not in name_a or " " not in name_b:
        return False
    return fuzz.token_sort_ratio(name_a, name_b) >= FUZZY_THRESHOLD


def block_key(record: dict[str, Any]) -> str:
    return record.get("domain") or record["company_key"]


def transform(rows: list[dict[str, Any]], default_source: str) -> TransformResult:
    """Blocking by company keeps fuzzy matching near-linear instead of O(n squared)."""
    result = TransformResult()
    by_email: dict[str, dict[str, Any]] = {}
    blocks: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for number, row in enumerate(rows, start=1):
        record, reasons = normalize_record(row, default_source)
        raw = {str(k): n.clean(v) for k, v in row.items()}
        if reasons:
            result.issues.append(RowIssue(number, "rejected", reasons, raw))
            continue
        record["row_number"], record["raw"] = number, raw
        if first := by_email.get(record["email"]):
            for key, value in record.items():  # keep one row, fill its gaps from the repeat
                if not first.get(key):
                    first[key] = value
            first["data_quality"] = quality_score(first)
            result.issues.append(RowIssue(
                number, "duplicate", [f"Same email as row {first['row_number']}"], raw))
            continue
        block = blocks[block_key(record)]
        if match := next((o for o in block if is_same_person(o, record)), None):
            result.issues.append(RowIssue(
                number, "possible_duplicate",
                [f"Similar name at the same company as row {match['row_number']}"], raw))
            continue
        by_email[record["email"]] = record
        block.append(record)
        result.records.append(record)
    return result
