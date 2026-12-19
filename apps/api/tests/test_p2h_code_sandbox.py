"""code_run: a throwaway folder, no secrets, limits, files back as documents."""

from __future__ import annotations

import asyncio
import os

import pytest

from hinaa_api.tools import code_sandbox as cs


def run(**kw):
    return asyncio.run(cs.code_run_handler(cs.CodeRunParams(**kw)))


def test_prints_come_back_and_input_files_are_readable():
    out = run(code="import sys\nprint(open('data.csv').read().splitlines()[1])\nprint(sys.stdin.read().upper())",
              files={"data.csv": "a,b\n1,2\n"}, stdin="hello")
    assert out["status"] == "success" and out["exitCode"] == 0
    assert out["stdout"].split() == ["1,2", "HELLO"]


def test_no_secret_from_hinas_environment_reaches_the_program(monkeypatch):
    monkeypatch.setenv("XKIRO_API_KEY", "sk-canary")
    out = run(code="import os\nprint([k for k, v in os.environ.items() if 'canary' in v or 'KEY' in k])")
    assert out["stdout"].strip() == "[]"


def test_a_crash_is_an_error_with_the_traceback():
    out = run(code="raise ValueError('boom')")
    assert out["status"] == "error" and out["exitCode"] != 0 and "ValueError: boom" in out["stderr"]


def test_a_runaway_program_is_stopped(monkeypatch):
    out = run(code="while True:\n    pass", timeout_seconds=2)
    assert out["status"] == "error" and (out["timedOut"] or out["exitCode"] != 0)
    assert out["durationSeconds"] < 10


def test_files_the_program_writes_become_documents(tmp_path, monkeypatch):
    monkeypatch.setattr(cs, "DOCS_DIR", tmp_path)
    out = run(code="open('report.txt','w').write('done')\nimport os\nos.makedirs('charts')\nopen('charts/a.svg','w').write('<svg/>')")
    names = sorted(f["name"] for f in out["files"])
    assert names == ["charts/a.svg", "report.txt"]
    report = next(f for f in out["files"] if f["name"] == "report.txt")
    assert (tmp_path / f"{report['docId']}_report.txt").read_text() == "done"
    assert report["downloadUrl"].endswith(report["docId"])


@pytest.mark.skipif(os.name != "posix", reason="memory limit is POSIX only")
def test_memory_is_limited():
    out = run(code="x = bytearray(4_000_000_000)\nprint('allocated')")
    assert out["status"] == "error" and "allocated" not in out["stdout"]


def test_unsafe_input_file_names_are_refused():
    with pytest.raises(ValueError):
        cs.CodeRunParams(code="print(1)", files={"../escape.txt": "x"})


def test_running_code_needs_approval_unless_the_owner_turns_it_off(monkeypatch):
    from hinaa_api.agent.tool_execution import classify
    from hinaa_api.config import get_settings

    monkeypatch.delenv("HINAA_CODE_RUN_AUTO_APPROVE", raising=False)
    assert classify("code_run", {"code": "print(1)"}, get_settings())[0] == "privileged"
    monkeypatch.setenv("HINAA_CODE_RUN_AUTO_APPROVE", "1")
    assert classify("code_run", {"code": "print(1)"}, get_settings())[0] == "write_local"
