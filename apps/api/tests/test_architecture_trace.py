"""Tracing is opt-in and its counters must not mistake resumes for calls."""
import asyncio
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import types

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "trace_architecture.py"


def test_architecture_tracing_is_off_by_default(tmp_path):
    env = dict(os.environ)
    env.pop("HINAA_ARCH_TRACE", None)
    output = tmp_path / "trace.json"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--flow", "a", "--output", str(output)],
        env=env, capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 2
    assert "Tracing is off" in result.stderr
    assert not output.exists()


async def test_architecture_counter_counts_calls_not_coroutine_resumes():
    spec = importlib.util.spec_from_file_location("architecture_trace_script", SCRIPT)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    fixture = types.ModuleType("hinaa_api.trace_counter_fixture")
    fixture.asyncio = asyncio
    exec("""class CounterFixture:
    def tick(self):
        return 1

    async def work(self):
        for _ in range(4):
            await asyncio.sleep(0)
        return 2
""", fixture.__dict__)
    instance = fixture.CounterFixture()
    trace = script.CallTrace()
    trace.start()
    try:
        for _ in range(100):
            instance.tick()
        assert await instance.work() == 2
    finally:
        result = trace.stop()
    rows = {r["function"]: r for r in result["calls"] if r["module"] == fixture.__name__}
    assert rows["CounterFixture.tick"]["count"] == 100
    assert rows["CounterFixture.work"]["count"] == 1
    assert rows["CounterFixture.work"]["class"] == "CounterFixture"
    assert not trace.seen
