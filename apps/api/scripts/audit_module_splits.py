"""Structural regression gate for Phase 1g's move-only module split."""

from __future__ import annotations

import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[3]


def canonical_definition(node: ast.AST, source_module: str) -> str:
    """Ignore import qualification only; retain conditions, calls, data and prompts."""
    node = copy.deepcopy(node)
    annotation_nodes: set[int] = set()
    for item in ast.walk(node):
        annotations = []
        if isinstance(item, ast.arg) and item.annotation:
            annotations.append(item.annotation)
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.returns:
            annotations.append(item.returns)
        if isinstance(item, ast.AnnAssign):
            annotations.append(item.annotation)
        for annotation in annotations:
            annotation_nodes.update(id(part) for part in ast.walk(annotation))

    class ImportQualification(ast.NodeTransformer):
        def visit_Attribute(self, item):
            item = self.generic_visit(item)
            if isinstance(item.value, ast.Name) and item.value.id in {"_legacy", "_context"}:
                return ast.copy_location(ast.Name(id=item.attr, ctx=item.ctx), item)
            return item

        def visit_Constant(self, item):
            if id(item) in annotation_nodes and isinstance(item.value, str):
                item.value = item.value.replace("_legacy.", "")
            return item

        def visit_ImportFrom(self, item):
            if item.level:
                item.module = importlib.util.resolve_name(
                    "." * item.level + (item.module or ""), source_module.rpartition(".")[0]
                )
                item.level = 0
            return item

    return ast.dump(ImportQualification().visit(node), include_attributes=False)


def definition_digest(node: ast.AST, source_module: str) -> str:
    return hashlib.sha256(canonical_definition(node, source_module).encode("utf-8")).hexdigest()


def normalize_contract(value):
    """Remove host-specific home paths, retaining all API/schema structure."""
    if isinstance(value, dict):
        return {key: normalize_contract(item) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize_contract(item) for item in value]
    if isinstance(value, str):
        home = str(Path.home())
        for spelling in (home, Path.home().as_posix(), repr(home)[1:-1]):
            value = value.replace(spelling, "<HOME>")
        if "<HOME>" in value:
            prefix, tail = value.split("<HOME>", 1)
            tail = tail.replace("\\", "/")
            while "//" in tail:
                tail = tail.replace("//", "/")
            value = prefix + "<HOME>" + tail
        return value.replace("WindowsPath(", "Path(").replace("PosixPath(", "Path(")
    return value


def audit_module_splits(repository: Path = REPOSITORY) -> dict:
    manifest = json.loads((repository / "docs/evidence/p1g-moves.json").read_text(encoding="utf-8"))
    # Feature PRs retain the immutable move manifest and record exact, reviewed
    # replacement digests. Unrelated definitions still use their original digest.
    key_for = lambda row: (row["source"], row["symbol"], row["destination"], row["sourceLine"])
    variants = {}
    originals = {key_for(row): row for row in manifest["moves"]}
    for name in ("p1h-intentional-ast-changes.json", "p2a-intentional-ast-changes.json"):
        changes_path = repository / "docs/evidence" / name
        changes = json.loads(changes_path.read_text(encoding="utf-8"))["changes"] if changes_path.exists() else []
        for row in changes:
            key = key_for(row)
            assert key in originals and row["reason"]
            prior = variants.get(key, originals[key])
            assert row["baselineSha256"] == prior["sha256"]
            variants[key] = row
    trees = {}
    mismatches = []
    for move in manifest["moves"]:
        destination = move["destination"]
        if destination not in trees:
            trees[destination] = ast.parse((repository / destination).read_text(encoding="utf-8"))
        module = move["source"].removeprefix("apps/api/").removesuffix(".py").replace("/", ".")
        candidates = (
            item
            for item in ast.walk(trees[destination])
            if getattr(item, "name", None) == move["symbol"]
        )
        variant = variants.get(key_for(move))
        expected = variant["sha256"] if variant else move["sha256"]
        if not any(definition_digest(item, module) == expected for item in candidates):
            mismatches.append({"symbol": move["symbol"], "destination": destination})
    sizes = sorted(
        (
            {
                "path": path.relative_to(repository).as_posix(),
                "lines": len(path.read_text(encoding="utf-8").splitlines()),
            }
            for path in (repository / "apps/api/hinaa_api").rglob("*.py")
        ),
        key=lambda item: (-item["lines"], item["path"]),
    )
    oversized = [row for row in sizes if row["lines"] > 1500]
    return {
        "base": manifest["base"],
        "definitionsChecked": len(manifest["moves"]),
        "mismatches": mismatches,
        "oversized": oversized,
        "top10": sizes[:10],
        "files": sizes,
    }


if __name__ == "__main__":
    report = audit_module_splits()
    print(json.dumps({key: value for key, value in report.items() if key != "files"}, indent=2))
    raise SystemExit(bool(report["mismatches"] or report["oversized"]))
