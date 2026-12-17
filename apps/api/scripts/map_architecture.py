"""Read-only AST dependency inventory for the Phase 1c evidence."""
from __future__ import annotations

import argparse
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess

REPO = Path(__file__).resolve().parents[3]
API = REPO / "apps/api"
TARGETS = [
    "agent/", "agents/", "memory/", "memory_v2/", "brain/", "brain_ledger.py",
    "run_ledger.py", "durable/runtime.py", "agents/event_log.py", "agent/persistence.py",
    "sandbox/docker_adapter.py", "sandbox/process_adapter.py", "agent/sandbox.py",
]


def module_name(path):
    value = path.relative_to(API).with_suffix("").as_posix().replace("/", ".")
    return value.removesuffix(".__init__")


def inventory(collection):
    tracked = subprocess.check_output(["git", "ls-files", "--", "*.py"], cwd=REPO, text=True).splitlines()
    paths = {REPO / value for value in tracked if (REPO / value).is_file()}
    # New evidence helpers/tests must also be visible before the first commit.
    paths.update((API / "scripts").glob("*architecture*.py"))
    paths.update((API / "tests").glob("test_architecture*.py"))
    modules = {module_name(p): p for p in paths if p.is_relative_to(API)}
    imports = []
    unresolved = []
    nodes = {}
    for path in sorted(paths):
        text = path.read_text(encoding="utf-8-sig")
        tree = ast.parse(text, filename=str(path))
        nodes[path] = tree
        module = module_name(path) if path.is_relative_to(API) else path.with_suffix("").relative_to(REPO).as_posix().replace("/", ".")
        package = module.split(".") if path.name == "__init__.py" else module.split(".")[:-1]
        for node in ast.walk(tree):
            targets = []
            kind = "static"
            if isinstance(node, ast.Import):
                targets = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                prefix = package[:len(package) - node.level + 1] if node.level else []
                base = ".".join(prefix + ([node.module] if node.module else []))
                targets = [base + "." + alias.name if base + "." + alias.name in modules else base for alias in node.names]
            elif isinstance(node, ast.Call):
                function = ast.unparse(node.func)
                if function in {"importlib.import_module", "import_module", "__import__"}:
                    kind = "dynamic-literal"
                    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                        target = node.args[0].value
                        if target.startswith("."):
                            unresolved.append({"file": path.relative_to(REPO).as_posix(), "line": node.lineno, "kind": "relative-dynamic"})
                        else:
                            targets = [target]
                    else:
                        unresolved.append({"file": path.relative_to(REPO).as_posix(), "line": node.lineno, "kind": "variable-dynamic"})
            for target in sorted(set(targets)):
                if target in modules and target.startswith("hinaa_api"):
                    imports.append({"file": path.relative_to(REPO).as_posix(), "line": node.lineno,
                                    "target": target, "kind": kind})
    cases = Counter()
    for line in collection.read_text(encoding="utf8").splitlines():
        clean = line.strip().replace(chr(92), "/")
        if clean.startswith("tests/") and "::" in clean:
            cases["apps/api/" + clean.split("::")[0]] += 1
    rows = []
    for target in TARGETS:
        root = API / "hinaa_api" / target
        selected = sorted(root.rglob("*.py")) if root.is_dir() else [root]
        selected_modules = {module_name(p) for p in selected}
        inbound = [i for i in imports if i["target"] in selected_modules]
        importers = sorted({i["file"] for i in inbound})
        test_files = [f for f in importers if f.startswith("apps/api/tests/")]
        prod_external = [f for f in importers if f.startswith("apps/api/hinaa_api/") and REPO / f not in selected]
        functions = sum(sum(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_") for n in ast.walk(nodes[REPO / f])) for f in test_files)
        rows.append({
            "target": target, "files": len(selected),
            "lines": sum(len(p.read_text(encoding="utf8").splitlines()) for p in selected),
            "runtime_importer_files": prod_external, "importer_files": importers, "imports": inbound,
            "direct_test_files": test_files, "test_function_definitions": functions,
            "collected_cases_in_direct_importer_files": sum(cases[f] for f in test_files),
        })
    per_module = []
    for name, path in sorted(modules.items()):
        if not name.startswith("hinaa_api"):
            continue
        inbound = [i for i in imports if i["target"] == name and i["file"] != path.relative_to(REPO).as_posix()]
        per_module.append({"module": name, "file": path.relative_to(REPO).as_posix(),
                           "importer_files": sorted({i["file"] for i in inbound})})
    selected_names = {module_name(p) for target in TARGETS
                      for p in ((API / "hinaa_api" / target).rglob("*.py")
                                if target.endswith("/") else [API / "hinaa_api" / target])}
    dead_candidates = [row for row in per_module
                       if not row["importer_files"] and Path(row["file"]).name != "__init__.py"]
    per_module = [row for row in per_module if row["module"] in selected_names]
    digest = hashlib.sha256()
    for path in sorted((API / "hinaa_api").rglob("*.py")):
        digest.update(path.relative_to(API / "hinaa_api").as_posix().encode())
        digest.update(path.read_bytes())
    return {
        "method": "AST static imports plus literal import_module/__import__; importer count is unique files; runtime importer excludes target internals and tests/scripts; lines use universal-newline splitlines including blanks; test counts are collected cases in directly importing files, not coverage",
        "runtime_source_sha256": digest.hexdigest(), "python_files_scanned": len(paths),
        "collected_cases": sum(cases.values()), "targets": rows, "modules": per_module,
        "zero_importer_implementation_candidates": dead_candidates,
        "unresolved_dynamic_imports": unresolved,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collection", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = inventory(args.collection)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    print("Static map:", len(result["targets"]), "targets;", result["collected_cases"], "collected cases")


if __name__ == "__main__":
    main()
