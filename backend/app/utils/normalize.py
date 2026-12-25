"""Pure normalisation helpers used by imports, API writes and CRM sync."""

import re
from urllib.parse import urlsplit

from app.core.constants import COMPANY_SIZES, INDUSTRIES

FREE_MAIL = frozenset({
    "gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com", "aol.com",
    "proton.me", "protonmail.com", "live.com", "msn.com",
})
_EMAIL = re.compile(r"^[a-z0-9._%+\-']+@(?:[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?\.)+[a-z]{2,}$")
_DOMAIN = re.compile(r"^(?:[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?\.)+[a-z]{2,}$")
_LEGAL = re.compile(
    r"[\s,]+(?:incorporated|inc|llc|ltd|limited|corporation|corp|company|co|gmbh|plc|pvt|"
    r"private|sa|ag|bv|pty|llp|lp)\.?$", re.I)
_SPACE = re.compile(r"\s+")

_INDUSTRY_ALIASES = {
    "software": "SaaS", "software as a service": "SaaS", "information technology": "SaaS",
    "it services": "SaaS", "technology": "SaaS", "financial services": "Fintech",
    "finance": "Fintech", "banking": "Fintech", "health care": "Healthcare",
    "health": "Healthcare", "medical": "Healthcare", "ecommerce": "E-commerce",
    "retail": "E-commerce", "transportation": "Logistics", "supply chain": "Logistics",
    "security": "Cybersecurity", "edtech": "Education", "entertainment": "Media",
    "utilities": "Energy", "consulting": "Professional Services", "property": "Real Estate",
} | {i.lower(): i for i in INDUSTRIES}

_COUNTRY_ALIASES = {
    "us": "United States", "usa": "United States", "u.s.": "United States",
    "u.s.a.": "United States", "united states of america": "United States",
    "america": "United States", "uk": "United Kingdom", "u.k.": "United Kingdom",
    "great britain": "United Kingdom", "england": "United Kingdom", "uae": "United Arab Emirates",
    "u.a.e.": "United Arab Emirates", "in": "India", "bharat": "India", "de": "Germany",
    "deutschland": "Germany", "ca": "Canada", "au": "Australia", "sg": "Singapore",
    "holland": "Netherlands", "the netherlands": "Netherlands",
}


def clean(value: object) -> str | None:
    """Collapse whitespace; treat blanks and null-like tokens as missing."""
    if value is None:
        return None
    text = _SPACE.sub(" ", str(value).replace("\x00", "")).strip()
    return None if text.lower() in {"", "nan", "none", "null", "n/a", "na", "-"} else text


def normalize_email(value: object) -> str | None:
    text = clean(value)
    if not text:
        return None
    text = text.lower().removeprefix("mailto:").replace(" ", "")
    return text if len(text) <= 320 and _EMAIL.match(text) else None


def normalize_phone(value: object) -> str | None:
    """Digits with an optional leading +. A country code is never guessed."""
    text = clean(value)
    if not text:
        return None
    text = re.split(r"(?i)\s*(?:ext\.?|x)\s*\d+$", text)[0]
    digits = re.sub(r"\D", "", text)
    plus = text.startswith("+")
    if digits.startswith("00"):
        digits, plus = digits[2:], True
    return f"{'+' if plus else ''}{digits}" if 7 <= len(digits) <= 15 else None


def normalize_domain(value: object) -> str | None:
    text = clean(value)
    if not text:
        return None
    text = text.lower()
    try:
        host = urlsplit(text if "://" in text else f"//{text}").hostname or ""
    except ValueError:
        return None
    host = host.removeprefix("www.").rstrip(".")
    return host if _DOMAIN.match(host) else None


def company_domain(website: object, email: str | None) -> str | None:
    """Prefer the website; fall back to a non-freemail e-mail domain."""
    domain = normalize_domain(website)
    if domain:
        return domain
    mail = email.rsplit("@", 1)[-1] if email else ""
    return mail if mail and mail not in FREE_MAIL else None


def clean_company(value: object) -> str | None:
    text = clean(value)
    if not text:
        return None
    return text.title() if text.isupper() and len(text) > 4 else text


def company_key(value: object) -> str:
    """Matching key: lower case, no legal suffix, no punctuation."""
    text = clean(value) or ""
    previous = None
    while previous != text:
        previous, text = text, _LEGAL.sub("", text)
    return _SPACE.sub(" ", re.sub(r"[^\w\s]", " ", text.lower())).strip()


def normalize_industry(value: object) -> str | None:
    text = clean(value)
    return _INDUSTRY_ALIASES.get(text.lower(), text) if text else None


def normalize_country(value: object) -> str | None:
    text = clean(value)
    return _COUNTRY_ALIASES.get(text.lower(), text) if text else None


def normalize_size(value: object) -> str | None:
    text = clean(value)
    if not text:
        return None
    compact = text.replace(",", "").replace(" ", "").replace("\u2013", "-")
    if compact in COMPANY_SIZES:
        return compact
    match = re.match(r"^(\d+)", compact)
    if not match:
        return None
    count = int(match.group(1))
    for band in COMPANY_SIZES[:-1]:
        low, high = (int(x) for x in band.split("-"))
        if low <= count <= high:
            return band
    return "5000+" if count > 5000 else None


def person_name(value: object) -> str | None:
    text = clean(value)
    if not text:
        return None
    return text.title() if text.isupper() or text.islower() else text
