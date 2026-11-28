import pytest
from hinaa_api.tools.react_agent_tools import (
    execute_terminal_execute,
    execute_write_file,
    execute_read_file,
    execute_edit_file,
    execute_list_directory,
    execute_search_codebase,
    execute_desktop_action,
    execute_task_complete,
)

@pytest.mark.asyncio
async def test_react_tools_filesystem_and_terminal(tmp_path):
    # 1. Test terminal execute
    term_res = await execute_terminal_execute({"command": "echo 'hoplite-test'", "runtime": "windows"})
    assert term_res.get("exit_code") == 0
    assert "hoplite-test" in term_res.get("stdout", "")

    # 2. Test write file
    test_file = "output/test_hoplite_receipt.txt"
    write_res = await execute_write_file({
        "file_path": test_file,
        "content": "Line 1: Hello Hoplite\nLine 2: Autonomous ReAct\nLine 3: Verified",
    })
    assert write_res.get("status") == "success"
    assert write_res.get("lines_written") == 3

    # 3. Test read file
    read_res = await execute_read_file({
        "file_path": test_file,
        "offset_line": 1,
        "line_count": 10,
    })
    assert "Hello Hoplite" in read_res.get("content", "")
    assert read_res.get("total_lines") == 3

    # 4. Test edit file
    edit_res = await execute_edit_file({
        "file_path": test_file,
        "target": "Line 2: Autonomous ReAct",
        "replacement": "Line 2: Surgical Patch Applied",
    })
    assert edit_res.get("status") == "success"
    assert edit_res.get("occurrences_replaced") == 1
    assert "Surgical Patch Applied" in edit_res.get("diff", "")

    # 5. Test search codebase
    search_res = await execute_search_codebase({
        "query": "Surgical Patch Applied",
    })
    assert search_res.get("count", 0) >= 1

    # 6. Test list directory
    list_res = await execute_list_directory({
        "dir_path": "output",
        "recursive": False,
    })
    assert list_res.get("count", 0) >= 1

    # 7. Test task complete
    complete_res = await execute_task_complete({
        "summary": "Completed all testing cleanly.",
        "evidence": ["output/test_hoplite_receipt.txt"],
    })
    assert complete_res.get("status") == "success"
    assert len(complete_res.get("evidence", [])) == 1

@pytest.mark.asyncio
async def test_desktop_action_returns_receipt():
    res = await execute_desktop_action({
        "action": "inspect_processes",
    })
    assert isinstance(res, dict)
    assert res.get("verified") is True
