"""Rebuild the generated parts of docs/api-documentation.md and docs/database-schema.md from the code.

Usage: cd backend && python ../scripts/generate_reference.py
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.database.base import Base  # noqa: E402
from app.main import app  # noqa: E402


def endpoints() -> str:
    groups: dict[str, list[str]] = {}
    for path, methods in app.openapi()["paths"].items():
        for method, op in methods.items():
            text = op.get("description", "").split("\n")[0] or op["summary"]
            groups.setdefault(op.get("tags", ["Other"])[0], []).append(f"| `{method.upper()}` | `{path}` | {text} |")
    return "\n\n".join(f"### {tag}\n\n| Method | Path | Purpose |\n|---|---|---|\n" + "\n".join(rows) for tag, rows in groups.items())


def diagram() -> str:
    lines = ["```mermaid", "erDiagram"]
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            for key in column.foreign_keys:
                target = key.column.table.name
                if target != "workspaces":
                    lines.append(f"  {target} {'|o' if column.nullable else '||'}--o{{ {table.name} : {column.name}")
    return "\n".join([*dict.fromkeys(lines), "```"])


def tables() -> str:
    rows = ["| Table | Columns | Unique rules |", "|---|---|---|"]
    for table in sorted(Base.metadata.tables.values(), key=lambda t: t.name):
        unique = ["(" + ", ".join(c.name for c in i.columns) + ")" for i in [*table.indexes, *table.constraints]
                  if getattr(i, "unique", False) or type(i).__name__ == "UniqueConstraint"]
        rows.append(f"| `{table.name}` | {', '.join(c.name for c in table.columns)} | {', '.join(sorted(set(unique))) or '-'} |")
    return "\n".join(rows)


def replace(name: str, blocks: dict[str, str]) -> None:
    path = ROOT / "docs" / name
    text = path.read_text(encoding="utf-8")
    for marker, content in blocks.items():
        text = re.sub(rf"(<!-- {marker}:start -->\n).*?(<!-- {marker}:end -->)", lambda m, c=content: f"{m[1]}{c}\n{m[2]}", text, flags=re.S)
    path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    replace("api-documentation.md", {"endpoints": endpoints()})
    replace("database-schema.md", {"diagram": diagram(), "tables": tables()})
