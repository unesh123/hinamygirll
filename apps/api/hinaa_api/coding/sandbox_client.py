"""HINA Harness v2 — Isolated Sandbox HTTP Client & Diagnostic Parsers.

Sends multi-file workspaces to `HINAA_SANDBOX_URL` (`http://sandbox:8090/exec`),
streams stdout/stderr logs, retries transient 5xx/network faults, and parses
structured diagnostics from `tsc`, `esbuild`, `vite`, `rollup`, `pytest`, and Python.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Callable, Iterable

import httpx

SANDBOX_URL = os.environ.get("HINAA_SANDBOX_URL", "http://sandbox:8090")
MAX_LOG = 200_000


@dataclass
class Diagnostic:
    tool: str
    file: str | None
    line: int | None
    col: int | None
    code: str | None
    message: str


@dataclass
class CmdResult:
    cmd: str
    code: int | None
    duration_ms: int
    stdout: str
    stderr: str
    timed_out: bool = False
    diagnostics: list[Diagnostic] = field(default_factory=list)


@dataclass
class ExecResult:
    ok: bool
    results: list[CmdResult]
    error: str | None = None
    error_class: str | None = None

    @property
    def diagnostics(self) -> list[Diagnostic]:
        return [d for r in self.results for d in r.diagnostics]

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "error": self.error,
            "error_class": self.error_class,
            "diagnostics": [asdict(d) for d in self.diagnostics[:50]],
            "results": [
                {
                    "cmd": r.cmd,
                    "code": r.code,
                    "duration_ms": r.duration_ms,
                    "timed_out": r.timed_out,
                    "tail": (r.stdout + "\n" + r.stderr)[-4000:],
                }
                for r in self.results
            ],
        }


class SandboxError(Exception):
    pass


TSC_RE = re.compile(r"^(?P<file>[^\s(][^(\n]*?)\((?P<line>\d+),(?P<col>\d+)\): error (?P<code>TS\d+): (?P<msg>.+)$", re.M)
ESBUILD_RE = re.compile(r"(?:✘|X) \[ERROR\] (?P<msg>[^\n]+)\n\s*\n\s*(?P<file>[^\s:]+):(?P<line>\d+):(?P<col>\d+):")
ROLLUP_RE = re.compile(r'Rollup failed to resolve import "(?P<imp>[^"]+)" from "(?P<file>[^"]+)"')
VITE_RE = re.compile(r"error during build:\s*\n(?P<msg>[^\n]+)")
PYTEST_RE = re.compile(r"^(?P<kind>FAILED|ERROR) (?P<file>[^:\s]+)(?:::(?P<test>\S+))?(?: - (?P<msg>.+))?$", re.M)
PY_TB_RE = re.compile(r"^(?P<file>[^\s:]+\.py):(?P<line>\d+): (?P<exc>\w+)", re.M)
PY_SYNTAX_RE = re.compile(r'File "(?P<file>[^"]+)", line (?P<line>\d+)[\s\S]*?SyntaxError: (?P<msg>[^\n]+)')


def parse_diagnostics(cmd: str, out: str) -> list[Diagnostic]:
    d: list[Diagnostic] = []
    if "tsc" in cmd:
        d += [
            Diagnostic("tsc", m["file"].strip(), int(m["line"]), int(m["col"]), m["code"], m["msg"].strip())
            for m in TSC_RE.finditer(out)
        ]
    if "vite" in cmd or "esbuild" in cmd:
        d += [
            Diagnostic("esbuild", m["file"], int(m["line"]), int(m["col"]), None, m["msg"].strip())
            for m in ESBUILD_RE.finditer(out)
        ]
        d += [
            Diagnostic("vite", m["file"], None, None, "UNRESOLVED_IMPORT", f'cannot resolve import "{m["imp"]}"')
            for m in ROLLUP_RE.finditer(out)
        ]
        if not d and (m := VITE_RE.search(out)):
            d.append(Diagnostic("vite", None, None, None, None, m["msg"].strip()))
    if "pytest" in cmd:
        locs: dict[str, int] = {}
        for m in PY_TB_RE.finditer(out):
            locs.setdefault(m["file"], int(m["line"]))
        for m in PYTEST_RE.finditer(out):
            d.append(
                Diagnostic(
                    "pytest",
                    m["file"],
                    locs.get(m["file"]),
                    None,
                    m["kind"],
                    f'{m["test"] or "collection"}: {m["msg"] or "see traceback"}',
                )
            )
        for m in PY_SYNTAX_RE.finditer(out):
            d.append(Diagnostic("python", m["file"], int(m["line"]), None, "SyntaxError", m["msg"]))
    seen, uniq = set(), []
    for x in d:
        k = (x.tool, x.file, x.line, x.code, x.message)
        if k not in seen:
            seen.add(k)
            uniq.append(x)
    return uniq


class SandboxClient:
    """Full workspace is re-sent on every call so retries are idempotent."""

    def __init__(
        self,
        base: str = SANDBOX_URL,
        timeout_sec: int = 900,
        on_log: Callable[[int, str, str], None] | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.base = base.rstrip("/")
        self.timeout_sec = timeout_sec
        self.on_log = on_log
        self.transport = transport
        self.sleep = sleep

    def exec(
        self,
        workspace_id: str,
        files: dict[str, str],
        commands: Iterable[str],
        delete: Iterable[str] = (),
        cmd_timeout_sec: int = 300,
        cwd: str = ".",
    ) -> ExecResult:
        cmds = list(commands)
        payload = {
            "workspace_id": workspace_id,
            "files": files,
            "delete": list(delete),
            "commands": [{"cmd": c, "cwd": cwd, "timeout_sec": cmd_timeout_sec} for c in cmds],
        }
        results: list[CmdResult] = [CmdResult(c, None, 0, "", "") for c in cmds]
        for attempt in range(1, 4):
            results = [CmdResult(c, None, 0, "", "") for c in cmds]
            try:
                self._stream(payload, results)
                break
            except (httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError, httpx.WriteError) as e:
                if attempt == 3:
                    return ExecResult(False, results, f"sandbox unreachable: {e}", "RETRYABLE")
            except httpx.HTTPStatusError as e:
                code = e.response.status_code
                cls = (
                    "AUTH"
                    if code in (401, 403)
                    else "BAD_SCHEMA"
                    if code in (400, 422)
                    else "RETRYABLE"
                    if code >= 500 or code == 429
                    else "FATAL"
                )
                if cls != "RETRYABLE" or attempt == 3:
                    return ExecResult(False, results, f"sandbox HTTP {code}: {e.response.text[:500]}", cls)
            except SandboxError as e:
                return ExecResult(False, results, str(e), "FATAL")
            self.sleep(0.5 * 2 ** (attempt - 1))

        for r in results:
            r.diagnostics = parse_diagnostics(r.cmd, r.stdout + "\n" + r.stderr)
            if r.code is None and not r.timed_out:
                r.diagnostics.append(Diagnostic("sandbox", None, None, None, "NO_EXIT", "command produced no exit event (stream cut?)"))
            if r.timed_out:
                r.diagnostics.append(Diagnostic("sandbox", None, None, None, "TIMEOUT", f"timed out after {cmd_timeout_sec}s"))
        return ExecResult(all(r.code == 0 for r in results), results)

    def _stream(self, payload: dict, results: list[CmdResult]) -> None:
        with httpx.Client(timeout=httpx.Timeout(self.timeout_sec, connect=10.0), transport=self.transport) as c:
            with c.stream("POST", f"{self.base}/exec", json=payload) as resp:
                if resp.status_code >= 400:
                    resp.read()
                    resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line.strip():
                        continue
                    ev = json.loads(line)
                    t = ev.get("type")
                    if t in ("stdout", "stderr"):
                        r = results[ev["i"]]
                        buf = getattr(r, t)
                        if len(buf) < MAX_LOG:
                            setattr(r, t, buf + ev.get("data", ""))
                        if self.on_log:
                            self.on_log(ev["i"], t, ev.get("data", ""))
                    elif t == "exit":
                        r = results[ev["i"]]
                        r.code = ev.get("code")
                        r.duration_ms = int(ev.get("duration_ms", 0))
                        r.timed_out = bool(ev.get("timed_out"))
                    elif t == "error":
                        raise SandboxError(ev.get("message", "sandbox error"))
