"""Write docs/openapi.json and docs/API_REFERENCE.md from the running application code.

Usage (from backend/):  python scripts/export_api_docs.py
The reference is generated, so it always matches the code; re-run after API changes.
"""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("ENVIRONMENT", "development")

from fastapi.routing import APIRoute  # noqa: E402

from app.main import create_application  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def _deps(dependant, acc):
    for sub in dependant.dependencies:
        acc.add(getattr(sub.call, "__qualname__", str(sub.call)))
        _deps(sub, acc)
    return acc


def _walk(routes, prefix=""):
    for r in routes:
        if isinstance(r, APIRoute):
            yield prefix + r.path, r
        elif type(r).__name__ == "_IncludedRouter":
            yield from _walk(r.original_router.routes, prefix + r.include_context.prefix)
        elif hasattr(r, "routes"):
            yield from _walk(r.routes, prefix + getattr(r, "prefix", ""))


def main() -> None:
    app = create_application()
    spec = app.openapi()
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "openapi.json").write_text(json.dumps(spec, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    access = {}
    for path, route in _walk(app.routes):
        deps = _deps(route.dependant, set())
        if any("require_roles" in d for d in deps):
            level = "admin"
        elif any("get_current" in d for d in deps):
            level = "signed in"
        else:
            level = "public"
        for method in route.methods:
            access[(method, path)] = level

    groups = defaultdict(list)
    for path, item in spec["paths"].items():
        for method, op in item.items():
            tag = (op.get("tags") or ["Other"])[0]
            groups[tag].append((path, method.upper(), op, access.get((method.upper(), path), "?")))

    lines = [
        "# PakFind API Reference",
        "",
        "Generated from the code by `backend/scripts/export_api_docs.py`; the machine-readable contract is "
        "`docs/openapi.json` (OpenAPI 3). Base path: `/api/v1`. Money is integer **paisa** (100 paisa = 1 PKR). "
        "Errors: `{\"detail\", \"error\", \"request_id\"}`. See `docs/FRONTEND_INTEGRATION.md` for the auth flow.",
        "",
        f"Endpoints: {sum(len(v) for v in groups.values())}",
        "",
    ]
    for tag in sorted(groups):
        lines += [f"## {tag}", "", "| Method | Path | Access | Summary |", "| --- | --- | --- | --- |"]
        for path, method, op, level in sorted(groups[tag]):
            summary = (op.get("summary") or "").replace("|", "\\|")
            if op.get("deprecated"):
                summary += " *(deprecated)*"
            lines.append(f"| {method} | `{path}` | {level} | {summary} |")
        lines.append("")
    (ROOT / "docs" / "API_REFERENCE.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote docs/openapi.json and docs/API_REFERENCE.md ({sum(len(v) for v in groups.values())} operations)")


if __name__ == "__main__":
    main()
