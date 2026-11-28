import pytest
from hinaa_api.tools.python_runner import handle_run_python


@pytest.mark.asyncio
async def test_run_python_basic_execution():
    code = """
x = 10 * 5
print(f"Computed value: {x}")
"""
    res = await handle_run_python(code=code, timeout_seconds=10.0)
    assert res["ok"] is True
    assert res["exit_code"] == 0
    assert "Computed value: 50" in res["stdout"]


@pytest.mark.asyncio
async def test_run_python_chart_artifact_capture():
    code = """
import matplotlib.pyplot as plt

plt.figure(figsize=(4, 3))
plt.plot([1, 2, 3, 4], [1, 4, 9, 16], label='Quadratic Growth')
plt.title('HINA Growth Metrics')
plt.legend()
plt.savefig('growth_chart.png')
print("Chart generated successfully.")
"""
    res = await handle_run_python(code=code, timeout_seconds=15.0)
    assert res["ok"] is True
    assert "Chart generated successfully." in res["stdout"]
    assert res["artifacts_count"] >= 1
    filenames = [a["filename"] for a in res["artifacts"]]
    assert "growth_chart.png" in filenames
    chart_artifact = next(a for a in res["artifacts"] if a["filename"] == "growth_chart.png")
    assert chart_artifact["is_image"] is True
    assert chart_artifact["size_bytes"] > 0


@pytest.mark.asyncio
async def test_run_python_timeout():
    code = """
import time
while True:
    time.sleep(0.1)
"""
    # 2 second timeout for fast test
    res = await handle_run_python(code=code, timeout_seconds=2.0)
    assert res["ok"] is False
    assert "timed out" in res["error"].lower()
    assert res["exit_code"] == -1


@pytest.mark.asyncio
async def test_run_python_exception_stderr():
    code = """
raise ValueError("Intentional computational error in sandbox")
"""
    res = await handle_run_python(code=code, timeout_seconds=10.0)
    assert res["ok"] is False
    assert res["exit_code"] != 0
    assert "ValueError" in res["stderr"]
