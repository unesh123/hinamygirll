"""Durable effect intent; reconcile known local writes, pause unknown outcomes."""

import asyncio
import hashlib
import os
from pathlib import Path
from uuid import uuid4
from ..errors import HinaaError


async def _test_write_barrier():
    # Only the subprocess CI harness enables this. It is not request-controlled.
    marker = os.environ.get("HINAA_RUN_TEST_WRITE_BARRIER")
    if os.environ.get("HINAA_RUN_TESTING") != "1" or not marker:
        return
    Path(marker).write_text("write-finished-before-receipt", encoding="utf8")
    while True:
        await asyncio.sleep(0.01)


async def execute_effect(store, owner, run_id, tool, arguments, invoke):
    stored = dict(arguments)
    if tool == "file_write":
        from ..tools.browser_automation import resolve_tool_file

        stored["file_path"] = str(resolve_tool_file(stored["file_path"]))
    key, status, result = store.reserve_effect(owner, run_id, tool, stored, run_id, uuid4().hex)
    if status == "completed":
        return result
    if status != "claimed":
        raise HinaaError(
            "EFFECT_OUTCOME_UNCERTAIN",
            "This action already started. Inspect the run; it will not be blindly repeated.",
            409,
        )
    value = await invoke()
    if tool == "file_write":
        target = Path(stored["file_path"])
        expected = hashlib.sha256(stored["content"].encode("utf8")).hexdigest()
        if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != expected:
            raise HinaaError(
                "FILE_WRITE_UNVERIFIED", "The requested file content was not observed.", 502
            )
        await _test_write_barrier()
    if isinstance(value, dict) and (
        value.get("error") or value.get("status") in {"error", "failed"}
    ):
        raise HinaaError("TOOL_FAILED", "Tool execution failed; inspect the run.", 502)
    store.complete_effect(owner, key, value)
    return value
