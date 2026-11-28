import pytest
import asyncio
from pathlib import Path
from hinaa_api.agent.react_runner import (
    handle_read_file,
    handle_write_file,
    handle_edit_file,
    handle_list_directory,
    handle_search_codebase,
    handle_terminal_execute,
    AutonomousReActRunner,
)

@pytest.mark.asyncio
async def test_react_crud_lifecycle():
    test_file = "test_module/sample.py"
    content = "def add(a, b):\n    return a + b\n\ndef sub(a, b):\n    return a - b\n"
    
    # 1. Write file
    write_res = await handle_write_file(test_file, content)
    assert write_res["status"] == "success"
    assert write_res["lines_written"] == 5

    # 2. Read file back
    read_res = await handle_read_file(test_file, offset_line=1, line_count=10)
    assert "error" not in read_res
    assert read_res["total_lines"] == 5
    assert "def add(a, b):" in read_res["content"]
    assert "1 |" in read_res["content"]

    # 3. Edit file surgically
    edit_res = await handle_edit_file(
        test_file,
        target="return a + b",
        replacement="return a + b  # optimized sum",
    )
    assert edit_res["status"] == "success"
    assert edit_res["occurrences_replaced"] == 1

    # 4. Read modified file
    read_mod = await handle_read_file(test_file)
    assert "optimized sum" in read_mod["content"]

    # 5. List directory
    list_res = await handle_list_directory("test_module")
    assert "error" not in list_res
    assert list_res["count"] >= 1
    assert any(e["name"] == "sample.py" for e in list_res["entries"])

    # 6. Search codebase
    search_res = await handle_search_codebase("optimized sum", file_pattern="*.py")
    assert "error" not in search_res
    assert search_res["count"] >= 1
    assert any("sample.py" in m["file"] for m in search_res["matches"])

@pytest.mark.asyncio
async def test_react_terminal_execute():
    res = await handle_terminal_execute("Write-Output 'HINA_AGENT_TEST_OK'")
    assert "error" not in res
    assert res["exit_code"] == 0
    assert "HINA_AGENT_TEST_OK" in res["stdout"]

def test_react_runner_tools_schema():
    runner = AutonomousReActRunner()
    assert runner.model_name
    assert len(runner.tools.function_declarations) >= 10
    names = [d.name for d in runner.tools.function_declarations]
    assert "terminal_execute" in names
    assert "read_file" in names
    assert "write_file" in names
    assert "edit_file" in names
    assert "list_directory" in names
    assert "search_codebase" in names
    assert "desktop_action" in names
    assert "browser_action" in names
    assert "web_search" in names
    assert "create_kinetic_reel" in names
    assert "task_complete" in names
