"""Deterministic fictional people and companies on reserved example domains."""

import random
from typing import Any

from app.core.constants import COMPANY_SIZES, INDUSTRIES, REVENUE_RANGES

FIRST = ("Amara", "Noah", "Priya", "Lucas", "Mei", "Omar", "Sofia", "Ethan", "Leila", "Mateo", "Hana", "Daniel", "Zara",
         "Felix", "Ingrid", "Arjun", "Chloe", "Yusuf", "Elena", "Marcus", "Nadia", "Oliver", "Fatima", "Hugo", "Isla", "Kofi")
LAST = ("Okafor", "Bennett", "Sharma", "Moreau", "Lin", "Haddad", "Rossi", "Walker", "Karimi", "Garcia", "Sato", "Novak",
        "Khan", "Weber", "Larsen", "Mehta", "Dubois", "Demir", "Petrova", "Reid", "Aziz", "Hughes", "Nasser", "Lindqvist")
PREFIX = ("Aster", "Blue", "Cobalt", "Delta", "Ember", "Fjord", "Granite", "Harbor", "Iris", "Juniper", "Kestrel", "Lumen",
          "Maple", "Nimbus", "Orchid", "Pioneer", "Quartz", "River", "Summit", "Timber", "Umber", "Vertex", "Willow", "Zephyr")
SUFFIX = ("Analytics", "Cloud", "Dynamics", "Freight", "Grid", "Health", "Labs", "Networks", "Payments", "Robotics", "Systems", "Works")
TITLES = ("Chief Revenue Officer", "VP of Sales", "Director of Revenue Operations", "Head of Growth", "Sales Manager",
          "Marketing Manager", "Operations Director", "Chief Technology Officer", "Founder", "Account Executive",
          "Business Analyst", "RevOps Lead", "VP of Marketing", "IT Manager", "Finance Director")
COUNTRIES = ("United States", "United Kingdom", "India", "Germany", "Canada", "Australia", "Singapore", "Netherlands")


def company(i: int, rng: random.Random) -> dict[str, Any]:
    name = f"{PREFIX[i % len(PREFIX)]} {SUFFIX[(i // len(PREFIX)) % len(SUFFIX)]}"
    cycle = i // (len(PREFIX) * len(SUFFIX))
    name = f"{name} {cycle + 1}" if cycle else name
    return {"name": name, "domain": f"{name.lower().replace(' ', '-')}.example.com",
            "industry": rng.choices(INDUSTRIES, weights=(24, 14, 11, 9, 7, 6, 10, 5, 4, 3, 5, 2))[0],
            "size": rng.choices(COMPANY_SIZES, weights=(8, 17, 25, 21, 14, 10, 5))[0],
            "country": rng.choices(COUNTRIES, weights=(35, 15, 15, 10, 9, 7, 5, 4))[0], "revenue": rng.choice(REVENUE_RANGES)}


def synthetic_rows(count: int, seed: int = 1, companies: int | None = None) -> list[dict[str, Any]]:
    rng = random.Random(seed)  # noqa: S311
    pool = [company(i, rng) for i in range(companies or max(5, count // 4))]
    rows: list[dict[str, Any]] = []
    used: set[tuple[str, str, str]] = set()
    while len(rows) < count:
        i = len(rows)
        org, first, last = pool[i % len(pool)], rng.choice(FIRST), rng.choice(LAST)
        if (org["name"], first, last) in used:
            continue
        used.add((org["name"], first, last))
        full = rng.random() > 0.15
        rows.append({
            "First Name": first, "Last Name": last, "Email": f"{first}.{last}@{org['domain']}".lower(),
            "Job Title": rng.choice(TITLES), "Company": org["name"], "Website": f"https://www.{org['domain']}",
            "Phone": f"+1 202 555 {rng.randint(100, 199):04d}" if full else "", "Industry": org["industry"] if full else "",
            "Employees": org["size"], "Country": org["country"], "Annual Revenue": org["revenue"] if rng.random() > 0.3 else "",
            "ID": f"syn-{seed}-{i}"})
    return rows
