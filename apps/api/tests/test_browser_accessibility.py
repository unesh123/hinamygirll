import pytest
from hinaa_api.tools.browser_accessibility import (
    parse_aria_interactive_elements,
    handle_browser_accessibility,
)


def test_parse_aria_interactive_elements():
    sample_snapshot = """
- heading "Welcome to HINA Admin" [level=1]
- button "Deploy Services"
- link "Documentation":
  - /url: "https://docs.hinaa.ai"
- textbox "Cluster Name":
  - /placeholder: prod-us-east
- checkbox "Enable High Availability"
- text: Unrelated passive text
"""
    elements = parse_aria_interactive_elements(sample_snapshot)
    assert len(elements) == 5
    assert elements[0]["id"] == 1
    assert elements[0]["role"] == "heading"
    assert elements[0]["name"] == "Welcome to HINA Admin"

    assert elements[1]["id"] == 2
    assert elements[1]["role"] == "button"
    assert elements[1]["name"] == "Deploy Services"

    assert elements[2]["id"] == 3
    assert elements[2]["role"] == "link"
    assert elements[2]["name"] == "Documentation"

    assert elements[3]["id"] == 4
    assert elements[3]["role"] == "textbox"
    assert elements[3]["name"] == "Cluster Name"

    assert elements[4]["id"] == 5
    assert elements[4]["role"] == "checkbox"
    assert elements[4]["name"] == "Enable High Availability"


@pytest.mark.asyncio
async def test_browser_accessibility_snapshot_and_interaction():
    # Use data URL with interactive form, button, and intentional console error
    html = """
    data:text/html,<html>
    <head><title>HINA Accessibility Ground</title></head>
    <body>
      <h1>Control Center</h1>
      <button onclick="console.log('Clicked action!'); console.error('Intentional test error');">Trigger Action</button>
      <input type='text' aria-label='Access Key' placeholder='Enter key...' />
    </body>
    </html>
    """
    # 1. Snapshot test
    res = await handle_browser_accessibility(url=html, action="snapshot")
    assert res["ok"] is True
    assert res["title"] == "HINA Accessibility Ground"
    assert len(res["interactive_elements"]) >= 2
    assert any("Trigger Action" in elem for elem in res["interactive_elements"])
    assert any("Access Key" in elem for elem in res["interactive_elements"])

    # 2. Click action via role + name
    click_res = await handle_browser_accessibility(
        url=html,
        action="click",
        role="button",
        name="Trigger Action",
    )
    assert click_res["ok"] is True
    assert "clicked button" in click_res["action_result"]
    assert any("Intentional test error" in err for err in click_res["console_errors"])

    # 3. Type action via role + name
    type_res = await handle_browser_accessibility(
        url=html,
        action="type",
        role="textbox",
        name="Access Key",
        text="secret-token-xyz",
    )
    assert type_res["ok"] is True
    assert "filled text" in type_res["action_result"]
