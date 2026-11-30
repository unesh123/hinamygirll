"""Tests for P28 parallel subagent isolation, ownership conflict guard, concurrency cap, and untrusted envelope."""

from __future__ import annotations

import asyncio
import os
import py_compile
import subprocess
from pathlib import Path

import pytest

from hinaa_api.errors import HinaaError
from hinaa_api.harness.loop_tools import validate_action
from hinaa_api.harness.tool_surface import build_surface
from hinaa_api.tools.subagent_fork import (
    SubagentTaskSpec,
    max_parallel_subagents,
    run_parallel_subagents,
    validate_ownership_disjoint,
)


def _init_temp_repo(repo: Path) -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "hina-test@example.com"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.name", "Hina Test"], cwd=str(repo), check=True)
    (repo / "src").mkdir(exist_ok=True)
    (repo / "src" / "mod_a.py").write_text("VAL_A = 1\n", encoding="utf-8")
    (repo / "src" / "mod_b.py").write_text("VAL_B = 1\n", encoding="utf-8")
    (repo / "src" / "mod_c.py").write_text("VAL_C = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True)
    subprocess.run(["git", "commit", "-m", "chore: init 3 modules"], cwd=str(repo), check=True, capture_output=True)
    return repo


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "owned_a,owned_b",
    [
        (["src/mod_a.py"], ["src/mod_a.py"]),
        (["src"], ["src/mod_b.py"]),
        (["."], ["src/mod_c.py"]),
        ([], ["src/mod_a.py"]),
    ],
)
async def test_overlapping_files_owned_rejected_before_any_subagent_starts(
    tmp_path: Path, owned_a: list[str], owned_b: list[str]
) -> None:
    started = 0

    async def spy_runner(spec: SubagentTaskSpec, work_dir: Path):
        nonlocal started
        started += 1
        return {"findings": "should never run"}

    specs = [
        SubagentTaskSpec(task="Task A", role="coder", files_owned=owned_a),
        SubagentTaskSpec(task="Task B", role="coder", files_owned=owned_b),
    ]
    assert len(validate_ownership_disjoint(specs)) >= 1
    with pytest.raises(HinaaError) as exc_info:
        await run_parallel_subagents(specs, workspace_root=str(tmp_path), runner=spy_runner)
    assert exc_info.value.code == "SUBAGENT_WRITE_CONFLICT"
    assert started == 0


@pytest.mark.asyncio
async def test_subagent_cannot_modify_outside_files_owned(tmp_path: Path) -> None:
    repo = _init_temp_repo(tmp_path / "violation_repo")

    async def rogue_runner(spec: SubagentTaskSpec, work_dir: Path):
        (work_dir / "src" / "mod_a.py").write_text("VAL_A = 10\n", encoding="utf-8")
        # Unauthorized write outside owned files!
        (work_dir / "src" / "mod_b.py").write_text("HACKED = True\n", encoding="utf-8")
        return {"findings": "attempted extra write"}

    specs = [SubagentTaskSpec(task="Modify A", role="coder", files_owned=["src/mod_a.py"])]
    res = await run_parallel_subagents(specs, workspace_root=str(repo), runner=rogue_runner, apply_to_parent=True)
    assert res["status"] == "error"
    assert res["results"][0]["status"] == "ownership_violation"
    assert (repo / "src" / "mod_b.py").read_text(encoding="utf-8") == "VAL_B = 1\n"


@pytest.mark.asyncio
async def test_three_isolated_concurrent_workers_bounded_and_integrated(tmp_path: Path) -> None:
    repo = _init_temp_repo(tmp_path / "parallel_repo")

    async def worker_runner(spec: SubagentTaskSpec, work_dir: Path):
        await asyncio.sleep(0.05)
        target = spec.files_owned[0]
        if target.endswith("mod_a.py"):
            (work_dir / target).write_text("VAL_A = 10\n", encoding="utf-8")
        elif target.endswith("mod_b.py"):
            (work_dir / target).write_text("VAL_B = 20\n", encoding="utf-8")
        elif target.endswith("mod_c.py"):
            (work_dir / target).write_text("VAL_C = 30\n", encoding="utf-8")
        return {"findings": f"Updated {target} cleanly"}

    specs = [
        SubagentTaskSpec(task="Set VAL_A=10", role="coder", files_owned=["src/mod_a.py"]),
        SubagentTaskSpec(task="Set VAL_B=20", role="coder", files_owned=["src/mod_b.py"]),
        SubagentTaskSpec(task="Set VAL_C=30", role="coder", files_owned=["src/mod_c.py"]),
    ]

    res = await run_parallel_subagents(specs, workspace_root=str(repo), isolate_worktrees=True, runner=worker_runner)
    assert res["status"] == "success"
    assert res["concurrency_cap"] == min(4, os.cpu_count() or 1)
    assert 1 <= res["peak_concurrent"] <= res["concurrency_cap"]
    assert sorted(res["parent_modified_files"]) == ["src/mod_a.py", "src/mod_b.py", "src/mod_c.py"]
    assert "untrusted=True" in res["untrusted_notice"]

    for item in res["results"]:
        assert item["untrusted"] is True
        assert item["findings"].startswith("[UNTRUSTED_SUBAGENT_RESULT:")
        assert item["status"] == "success"

    # Parent verifies integrated files compile and evaluate cleanly
    for fname in ("mod_a.py", "mod_b.py", "mod_c.py"):
        py_compile.compile(str(repo / "src" / fname), doraise=True)
    assert "VAL_A = 10" in (repo / "src" / "mod_a.py").read_text(encoding="utf-8")
    assert "VAL_B = 20" in (repo / "src" / "mod_b.py").read_text(encoding="utf-8")
    assert "VAL_C = 30" in (repo / "src" / "mod_c.py").read_text(encoding="utf-8")
    assert max_parallel_subagents() == min(4, os.cpu_count() or 1)


def test_subagent_fork_batch_on_runtime_a_surface_and_rejected_when_unwired() -> None:
    surface = {s.name: s for s in build_surface()}
    assert "subagent_fork" in surface
    assert "subagent_fork_batch" in surface

    spec, parsed, err = validate_action(
        {
            "type": "subagent_fork_batch",
            "specs": [{"task": "check", "files_owned": ["docs/a.md"]}],
            "confirm": True,
        },
        surface=surface,
    )
    assert err is None and spec is not None and parsed is not None

    unwired = {s.name: s for s in build_surface(enabled={"read_file"})}
    bad_spec, _, bad_err = validate_action(
        {"type": "subagent_fork_batch", "specs": [], "confirm": True},
        surface=unwired,
    )
    assert bad_spec is None and bad_err and "unknown action type" in bad_err
