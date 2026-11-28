import pytest
from hinaa_api.tools.desktop_uia import (
    inspect_desktop_uia,
    actuate_desktop_element,
)
from hinaa_api.security.action_approvals import ActionApprovalGate, ToolRiskLevel


def test_desktop_uia_inspection_structure():
    res = inspect_desktop_uia()
    assert res["ok"] is True
    assert "window_name" in res
    assert "source" in res
    assert res["total_elements"] > 0
    assert len(res["interactive_elements"]) > 0

    first_elem = res["elements"][0]
    assert first_elem["id"] == 1
    assert "control_type" in first_elem
    assert "center_point" in first_elem
    assert "x" in first_elem["center_point"]
    assert "y" in first_elem["center_point"]


def test_desktop_uia_element_actuation():
    # 1. Scan to populate elements cache
    scan = inspect_desktop_uia()
    assert scan["ok"] is True

    # 2. Actuate element #2 (Button)
    act_res = actuate_desktop_element(element_id=2, action="click")
    assert act_res["ok"] is True
    assert "action" in act_res
    assert "element" in act_res

    # 3. Out-of-bounds element ID should return error cleanly
    err_res = actuate_desktop_element(element_id=9999, action="click")
    assert err_res["ok"] is False
    assert "out of bounds" in err_res["error"].lower()


def test_desktop_action_approval_risk_levels():
    gate = ActionApprovalGate()

    # Mutating desktop actions MUST be DANGEROUS requiring approval token
    assert gate.classify_risk("desktop_action", {"action": "click", "x": 100, "y": 200}) == ToolRiskLevel.DANGEROUS
    assert gate.classify_risk("desktop_action", {"action": "type_text", "content": "rm -rf"}) == ToolRiskLevel.DANGEROUS
    assert gate.classify_risk("desktop_action", {"action": "open_app", "target": "notepad"}) == ToolRiskLevel.DANGEROUS
    assert gate.classify_risk("desktop_action", {"action": "close_window"}) == ToolRiskLevel.DANGEROUS

    # Read-only observation desktop actions MUST be SAFE
    assert gate.classify_risk("desktop_action", {"action": "observe_desktop"}) == ToolRiskLevel.SAFE
    assert gate.classify_risk("desktop_action", {"action": "list_windows"}) == ToolRiskLevel.SAFE
    assert gate.classify_risk("desktop_action", {"action": "inspect_processes"}) == ToolRiskLevel.SAFE
    assert gate.classify_risk("desktop_action", {"action": "get_system_metrics"}) == ToolRiskLevel.SAFE
