"""Tests for durable server-side Director runs (restart recovery, owner scoping, cancel)
and Claude-Code surgical computer workspace tools (edit_file, grep_files)."""

from __future__ import annotations

from pathlib import Path

import pytest

from hinaa_api.computer.service import PersistentComputerService
from hinaa_api.routers.director_runs_router import DirectorRunStore


def test_director_run_store_restart_recovery_and_cancel(tmp_path: Path) -> None:
    store1 = DirectorRunStore(root=tmp_path / "runs")
    created = store1.create(
        tenant_id="t1",
        user_id="u1",
        goal="Build a Kathmandu coffee site",
        conversation_id="conv-1",
        project_id="coffee",
        model="deepseek-v4.1-flash-1017",
        max_steps=8,
    )
    rid = created["runId"]
    assert created["status"] == "running"

    cp = store1.checkpoint(
        rid,
        tenant_id="t1",
        user_id="u1",
        patch={"currentStep": 2, "plan": [{"title": "Build page", "done": True}], "log": ["Built index.html"]},
    )
    assert cp["checkpointSeq"] == 2
    assert cp["currentStep"] == 2

    # Cross-tenant read must fail closed
    with pytest.raises(PermissionError):
        store1.get(rid, tenant_id="t2", user_id="u2")

    # Simulated backend restart -> new DirectorRunStore instance sees orphaned `running` run
    store2 = DirectorRunStore(root=tmp_path / "runs")
    recovered = store2.get(rid, tenant_id="t1", user_id="u1")
    assert recovered is not None
    assert recovered["status"] == "interrupted"
    assert recovered["resumable"] is True
    assert recovered["currentStep"] == 2

    # Resume -> complete
    resumed = store2.resume(rid, tenant_id="t1", user_id="u1")
    assert resumed["status"] == "running"
    assert resumed["resumable"] is False

    # Cancel immutability: stale checkpoint must not resurrect cancelled run
    r2 = store2.create(tenant_id="t1", user_id="u1", goal="Long task")
    store2.cancel(r2["runId"], tenant_id="t1", user_id="u1")
    stale = store2.checkpoint(r2["runId"], tenant_id="t1", user_id="u1", patch={"status": "running", "currentStep": 5})
    assert stale["status"] == "cancelled"


def test_computer_surgical_edit_and_grep(tmp_path: Path) -> None:
    svc = PersistentComputerService(storage_root=tmp_path / "computer")
    svc.write_file(
        tenant_id="t1",
        user_id="u1",
        project_id="proj-a",
        rel_path="src/app.py",
        content="def greet(name):\n    return f'hi {name}'\n\ndef add(a, b):\n    return a - b\n",
    )
    # Missing target raises ValueError
    with pytest.raises(ValueError, match="not found"):
        svc.edit_file(tenant_id="t1", user_id="u1", project_id="proj-a", rel_path="src/app.py", target="nonexistent", replacement="x")

    # Ambiguous target without replace_all raises ValueError
    with pytest.raises(ValueError, match="matched 2 times"):
        svc.edit_file(tenant_id="t1", user_id="u1", project_id="proj-a", rel_path="src/app.py", target="return", replacement="yield")

    # Surgical fix
    res = svc.edit_file(
        tenant_id="t1",
        user_id="u1",
        project_id="proj-a",
        rel_path="src/app.py",
        target="return a - b",
        replacement="return a + b",
    )
    assert res["replacements"] == 1
    assert "return a + b" in svc.read_file(tenant_id="t1", user_id="u1", project_id="proj-a", rel_path="src/app.py")["content"]

    # Grep literal + regex
    lit = svc.grep_files(tenant_id="t1", user_id="u1", project_id="proj-a", pattern="return a + b")
    assert lit["total"] == 1
    assert lit["matches"][0]["path"] == "src/app.py"
    assert lit["matches"][0]["line"] == 5

    rx = svc.grep_files(tenant_id="t1", user_id="u1", project_id="proj-a", pattern=r"^def \w+\(", is_regex=True)
    assert rx["total"] == 2
