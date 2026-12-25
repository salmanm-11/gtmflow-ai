"""Allowlisted condition language shared by automations and routing. Nothing is evaluated as code."""

from typing import Any

from app.core.constants import COMPANY_SIZES

FIELDS = ("score", "industry", "company_size", "status", "signal_type", "location", "source", "classification")
OPERATORS = ("gt", "gte", "lt", "lte", "eq", "neq", "in")


def _rank(field: str, value: Any) -> float | None:
    if field == "company_size":
        return float(COMPANY_SIZES.index(value)) if value in COMPANY_SIZES else None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def check(condition: dict[str, Any], facts: dict[str, Any]) -> bool:
    field, op, expected = condition["field"], condition["op"], condition["value"]
    if field not in FIELDS or op not in OPERATORS:
        return False
    actual = facts.get(field)
    if actual is None:
        return False
    if op in ("gt", "gte", "lt", "lte"):
        a, b = _rank(field, actual), _rank(field, expected)
        if a is None or b is None:
            return False
        return {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op]
    if op == "in":
        options = expected if isinstance(expected, list) else str(expected).split(",")
        return str(actual).lower() in {str(o).strip().lower() for o in options}
    same = str(actual).lower() == str(expected).lower()
    return same if op == "eq" else not same


def matches(conditions: list[dict[str, Any]], facts: dict[str, Any]) -> bool:
    return all(check(c, facts) for c in conditions)


def lead_facts(lead: Any | None, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    facts = {f: getattr(lead, f, None) for f in FIELDS} if lead is not None else {}
    return facts | (extra or {})
