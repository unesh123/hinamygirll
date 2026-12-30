"""Explicit source-length requirements for a standalone HTML deliverable."""
import re
from pathlib import Path


_LIMIT = re.compile(
    r"\b(?:keep\s+(?:the\s+)?)?(?:file|html(?:\s+(?:file|source|code))?|page source|index\.html)"
    r"\s+(?:length\s+)?(?P<op>under|below|less than|at most|no more than|within)"
    r"\s+(?P<n>\d{1,3}(?:,\d{3})+|\d{1,8})\s+(?:characters?|chars?)\b",
    re.I,
)


def page_limit(goal: str) -> int | None:
    match = _LIMIT.search(goal)
    if not match:
        return None
    n = int(match["n"].replace(",", ""))
    return n - int(match["op"].lower() in {"under", "below", "less than"})


def page_hint(goal: str) -> str:
    limit = page_limit(goal)
    if limit is None:
        return ""
    return (
        f"\nHTML source limit {limit} characters including markup, spaces, CSS and JS. "
        f"Aim for {max(0, limit * 3 // 4)}. Use short native HTML controls and concise CSS. "
        "Keep all requested behavior. Avoid decorative extras. After a successful write "
        "and passing desktop and phone checks, finish without rewriting.\n"
    )


def check_saved_pages(root: str, paths: list[str], limit: int) -> list[dict]:
    base = Path(root).resolve()
    checks = []
    for name in dict.fromkeys(paths):
        if not name.lower().endswith((".html", ".htm")):
            continue
        check = {"check": "html_characters", "target": name, "limit": limit, "passed": False}
        try:
            path = (base / name).resolve()
            if not path.is_relative_to(base) or not path.is_file():
                raise ValueError
            count = len(path.read_bytes().decode("utf-8"))
            check.update(characters=count, passed=count <= limit)
            if count > limit:
                check["error"] = f"{name} has {count} characters. Remove at least {count - limit}."
        except (OSError, ValueError, RuntimeError):
            check["error"] = f"Could not verify saved HTML for {name}."
        checks.append(check)
    return checks
