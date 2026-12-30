"""Golden evals for HINA Harness v2 patcher + sandbox client. Deterministic, offline, < 2s."""

from __future__ import annotations

import json
import sys
import tempfile
import time
import traceback
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hinaa_api.coding.patcher import apply_patches
from hinaa_api.coding.sandbox_client import SandboxClient, parse_diagnostics

CASES = []


def case(fn):
    CASES.append(fn)
    return fn


def ws(files: dict[str, str | bytes]) -> Path:
    d = Path(tempfile.mkdtemp(prefix="hina-eval-"))
    for p, c in files.items():
        f = d / p
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(c if isinstance(c, bytes) else c.encode("utf-8"))
    return d


@case
def p1_exact_and_indent_tolerant():
    d = ws({"a.py": "class A:\n    def f(self):\n        x = 1\n        return x\n"})
    r = apply_patches(d, [{"path": "a.py", "find": "def f(self):\n    x = 1", "replace": "def f(self):\n    x = 2\n    y = 3"}])
    assert r.ok, r.error
    assert r.modes[0] == "indent-tolerant"
    assert (d / "a.py").read_text() == "class A:\n    def f(self):\n        x = 2\n        y = 3\n        return x\n"
    r2 = apply_patches(d, [{"path": "a.py", "find": "return x", "replace": "return x + y"}])
    assert r2.ok and r2.modes[0] == "exact"


@case
def p2_ambiguous_rejected_nothing_written():
    src = "v = 1\nv = 1\n"
    d = ws({"b.py": src})
    r = apply_patches(d, [{"path": "b.py", "find": "v = 1", "replace": "v = 2"}])
    assert not r.ok and "2 times" in r.error
    assert (d / "b.py").read_text() == src


@case
def p3_multi_file_all_or_nothing():
    d = ws({"x.ts": "export const a = 1;\n", "y.ts": "export const b = 2;\n"})
    r = apply_patches(
        d,
        [
            {"path": "x.ts", "find": "a = 1", "replace": "a = 10"},
            {"path": "y.ts", "find": "DOES_NOT_EXIST", "replace": "z"},
        ],
    )
    assert not r.ok and r.failed_index == 1
    assert (d / "x.ts").read_text() == "export const a = 1;\n", "first file must be untouched"


@case
def p4_syntax_precheck_and_crlf_preserved():
    d = ws({"c.py": b"a = 1\r\nb = 2\r\n"})
    bad = apply_patches(d, [{"path": "c.py", "find": "b = 2", "replace": "def g(:"}])
    assert not bad.ok and "syntax pre-check failed" in bad.error
    assert (d / "c.py").read_bytes() == b"a = 1\r\nb = 2\r\n"
    good = apply_patches(d, [{"path": "c.py", "find": "b = 2", "replace": "b = 3"}])
    assert good.ok and (d / "c.py").read_bytes() == b"a = 1\r\nb = 3\r\n"


@case
def p5_path_escape_and_create_guard():
    d = ws({"ok.py": "x = 1\n"})
    r = apply_patches(d, [{"path": "../evil.py", "create": "import os"}])
    assert not r.ok and "escapes workspace" in r.error
    r2 = apply_patches(d, [{"path": "ok.py", "create": "y = 2\n"}])
    assert not r2.ok and "file exists" in r2.error


@case
def s1_parsers_tsc_esbuild_vite_pytest():
    tsc = "src/a.ts(3,7): error TS2322: Type 'string' is not assignable to type 'number'.\n"
    d = parse_diagnostics("npx tsc --noEmit --pretty false", tsc)
    assert d[0].file == "src/a.ts" and d[0].line == 3 and d[0].code == "TS2322"
    esb = '✘ [ERROR] Expected ";" but found "}"\n\n    src/b.tsx:10:4:\n      10 │     }\n'
    rollup = '[vite]: Rollup failed to resolve import "three/addons/x.js" from "src/scene.ts".\n'
    d = parse_diagnostics("npx vite build", esb + rollup)
    assert any(x.file == "src/b.tsx" and x.line == 10 for x in d)
    assert any(x.code == "UNRESOLVED_IMPORT" and x.file == "src/scene.ts" for x in d)
    py = "api/test_calc.py:3: AssertionError\nFAILED api/test_calc.py::test_add - assert 0 == 4\n"
    d = parse_diagnostics("python -m pytest -q -rf --tb=short", py)
    assert d[0].file == "api/test_calc.py" and d[0].line == 3 and "test_add" in d[0].message


@case
def s2_sandbox_stream_retry_and_diagnostics():
    calls = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, text="busy")
        body = json.loads(req.content)
        assert body["files"]["src/a.ts"] and len(body["commands"]) == 2
        events = [
            {"type": "stdout", "i": 0, "data": "src/a.ts(1,14): error TS2322: Type 'string' is not assignable to type 'number'.\n"},
            {"type": "exit", "i": 0, "code": 2, "duration_ms": 900},
            {"type": "stdout", "i": 1, "data": "1 passed in 0.02s\n"},
            {"type": "exit", "i": 1, "code": 0, "duration_ms": 400},
        ]
        return httpx.Response(200, text="\n".join(json.dumps(e) for e in events))

    logs = []
    c = SandboxClient(
        base="http://sandbox:8090",
        transport=httpx.MockTransport(handler),
        on_log=lambda i, s, d: logs.append((i, s)),
        sleep=lambda s: None,
    )
    r = c.exec(
        "ws-1",
        {"src/a.ts": 'export const n: number = "x";'},
        ["npx tsc --noEmit --pretty false", "python -m pytest -q -rf --tb=short"],
    )
    assert calls["n"] == 2, "must retry 503 once"
    assert not r.ok and r.results[0].code == 2 and r.results[1].code == 0
    assert r.diagnostics and r.diagnostics[0].code == "TS2322" and r.diagnostics[0].line == 1
    assert (0, "stdout") in logs and (1, "stdout") in logs, "streamed logs must reach on_log"
    d = r.to_dict()
    assert d["ok"] is False and d["diagnostics"][0]["code"] == "TS2322" and len(d["results"]) == 2

    calls["n"] = 0
    c2 = SandboxClient(
        transport=httpx.MockTransport(lambda req: (calls.__setitem__("n", calls["n"] + 1), httpx.Response(422, text="bad payload"))[1]),
        sleep=lambda s: None,
    )
    r2 = c2.exec("ws-2", {}, ["npm test"])
    assert calls["n"] == 1 and r2.error_class == "BAD_SCHEMA"

    c3 = SandboxClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, text=json.dumps({"type": "stdout", "i": 0, "data": "building..."}))),
        sleep=lambda s: None,
    )
    r3 = c3.exec("ws-3", {}, ["npx vite build"])
    assert not r3.ok and any(x.code == "NO_EXIT" for x in r3.diagnostics)


if __name__ == "__main__":
    t0, failed = time.time(), 0
    for fn in CASES:
        s = time.time()
        try:
            fn()
            print(f"PASS {fn.__name__} ({(time.time() - s) * 1000:.0f}ms)")
        except Exception:
            failed += 1
            print(f"FAIL {fn.__name__}\n" + "".join("    " + l for l in traceback.format_exc().splitlines(True)[-6:]))
    print(f"\n{len(CASES) - failed}/{len(CASES)} passed in {(time.time() - t0) * 1000:.0f}ms")
    sys.exit(1 if failed else 0)
