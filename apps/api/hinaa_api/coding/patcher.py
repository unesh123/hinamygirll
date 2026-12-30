"""Atomic multi-file search/replace patch engine for HINA Harness v2.

Order: exact unique match -> indentation/whitespace-tolerant unique match ->
syntax pre-check -> atomic commit with rollback.
Nothing touches disk until every patch and every syntax check passes.
"""

from __future__ import annotations

import ast
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

SyntaxCheck = Callable[[str, str], "str | None"]
BatchCheck = Callable[[dict[str, str]], list[str]]


class PatchError(Exception):
    def __init__(self, index: int, path: str, reason: str):
        super().__init__(f"patch[{index}] {path}: {reason}")
        self.index = index
        self.path = path
        self.reason = reason


@dataclass
class PatchResult:
    ok: bool
    changed: list[str] = field(default_factory=list)
    modes: dict[int, str] = field(default_factory=dict)
    error: str | None = None
    failed_index: int | None = None


def builtin_syntax_check(path: str, content: str) -> str | None:
    ext = Path(path).suffix.lower()
    try:
        if ext == ".py":
            ast.parse(content, filename=path)
        elif ext == ".json":
            json.loads(content)
    except SyntaxError as e:
        return f"SyntaxError line {e.lineno}: {e.msg}"
    except json.JSONDecodeError as e:
        return f"JSON error line {e.lineno}: {e.msg}"
    return None


def _ws(line: str) -> int:
    return len(line) - len(line.lstrip(" \t"))


def _norm(line: str) -> str:
    return re.sub(r"\s+", " ", line.strip())


def _trim_blank(lines: list[str]) -> list[str]:
    while lines and not lines[0].strip():
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return lines


def _fuzzy_replace(text: str, find: str, replace: str) -> str:
    tl, fl = text.split("\n"), _trim_blank(find.split("\n"))
    if not fl:
        raise ValueError("empty find")
    fn = [_norm(l) for l in fl]
    hits = [i for i in range(len(tl) - len(fl) + 1) if all(_norm(tl[i + j]) == fn[j] for j in range(len(fl)))]
    if not hits:
        raise ValueError("find not found (exact or indentation-tolerant)")
    if len(hits) > 1:
        raise ValueError(f"find ambiguous: {len(hits)} tolerant matches at lines {[h + 1 for h in hits[:5]]}; add context")
    i = hits[0]
    file_indent, find_indent = tl[i][: _ws(tl[i])], _ws(fl[0])
    out = [("" if not l.strip() else file_indent + l[min(_ws(l), find_indent) :]) for l in _trim_blank(replace.split("\n"))]
    return "\n".join(tl[:i] + out + tl[i + len(fl) :])


def apply_patches(
    root: str | Path,
    patches: list[dict],
    syntax_check: SyntaxCheck | None = builtin_syntax_check,
    batch_check: BatchCheck | None = None,
) -> PatchResult:
    root = Path(root).resolve()
    original: dict[Path, bytes | None] = {}
    staged: dict[Path, str | None] = {}
    modes: dict[int, str] = {}
    try:
        for i, p in enumerate(patches):
            rel = p.get("path") or ""
            fp = (root / rel).resolve()
            if fp == root or root not in fp.parents:
                raise PatchError(i, rel, "path escapes workspace")
            if fp not in original:
                original[fp] = fp.read_bytes() if fp.exists() else None
            cur = staged[fp] if fp in staged else (original[fp].decode("utf-8") if original[fp] is not None else None)

            if p.get("delete"):
                if cur is None:
                    raise PatchError(i, rel, "cannot delete missing file")
                staged[fp] = None
                modes[i] = "delete"
                continue
            if p.get("create") is not None:
                if cur is not None and not p.get("overwrite"):
                    raise PatchError(i, rel, "file exists; use find/replace (or overwrite: true)")
                staged[fp] = p["create"]
                modes[i] = "create"
                continue
            if cur is None:
                raise PatchError(i, rel, "file not found")
            find, rep = p.get("find"), p.get("replace")
            if not find or rep is None:
                raise PatchError(i, rel, "find (non-empty) and replace are required")

            nl = "\r\n" if "\r\n" in cur else "\n"
            text, f, r = cur.replace("\r\n", "\n"), find.replace("\r\n", "\n"), rep.replace("\r\n", "\n")
            n = text.count(f)
            if n == 1:
                new, modes[i] = text.replace(f, r, 1), "exact"
            elif n > 1:
                raise PatchError(i, rel, f"find matches {n} times; include more surrounding lines")
            else:
                try:
                    new, modes[i] = _fuzzy_replace(text, f, r), "indent-tolerant"
                except ValueError as e:
                    raise PatchError(i, rel, str(e))
            staged[fp] = new.replace("\n", nl) if nl != "\n" else new

        relmap = {str(fp.relative_to(root)): c for fp, c in staged.items() if c is not None}
        if syntax_check:
            for rel, c in relmap.items():
                if err := syntax_check(rel, c):
                    raise PatchError(-1, rel, f"syntax pre-check failed: {err}")
        if batch_check and (errs := batch_check(relmap)):
            raise PatchError(-1, "*", "batch syntax check failed: " + "; ".join(errs[:10]))

        written: list[Path] = []
        try:
            for fp, c in staged.items():
                if c is None:
                    fp.unlink()
                    written.append(fp)
                    continue
                fp.parent.mkdir(parents=True, exist_ok=True)
                fd, tmp = tempfile.mkstemp(dir=fp.parent, prefix=".hina-", suffix=".tmp")
                with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
                    fh.write(c)
                if original[fp] is not None and fp.exists():
                    os.chmod(tmp, fp.stat().st_mode)
                os.replace(tmp, fp)
                written.append(fp)
        except Exception as e:
            for w in written:
                if original[w] is None:
                    w.unlink(missing_ok=True)
                else:
                    w.write_bytes(original[w])
            raise PatchError(-1, "*", f"write failed, rolled back {len(written)} file(s): {e}")
        return PatchResult(True, sorted(str(fp.relative_to(root)) for fp in staged), modes)
    except PatchError as e:
        return PatchResult(False, [], modes, str(e), e.index)
