def test_feedback_is_not_an_application_launch():
    from hinaa_api.tools.intent_gate import sanction_tools

    for text in ("i thiught you will understnd automatically adn also start orking liek an ai agent but you are just replying rndomly hina .",
                 "start rendering the video", "run the tests", "start working"):
        assert "computer_operator" not in sanction_tools(text).allowed
    for text in ("open notepad", "open netflix", "launch test-editor", "open theapp application"):
        assert "computer_operator" in sanction_tools(text).allowed


import pytest

@pytest.mark.parametrize("text", ["open it", "open this", "open that", "open up",
    "open file", "open link", "open tab", "open folder", "open it.", "start working"])
def test_ambiguous_launch_never_touches_desktop(text):
    from hinaa_api.tools.intent_gate import sanction_tools
    assert "computer_operator" not in sanction_tools(text).allowed
    assert "app_launch" not in sanction_tools(text).allowed

@pytest.mark.parametrize("text", ["open google.com", "open https://google.com/path",
    "launch example.org/page", "open https://example.org/installer.exe"])
def test_dotted_or_slash_targets_use_browser(text):
    from hinaa_api.tools.intent_gate import sanction_tools
    result = sanction_tools(text)
    assert result.allowed == {"browser_navigate"}
    assert result.parameters["browser_navigate"]["url"].startswith("https://")

@pytest.mark.parametrize("text", ["open spotify", "please launch discord"])
def test_named_app_launches_are_preserved(text):
    from hinaa_api.tools.intent_gate import sanction_tools
    assert "computer_operator" in sanction_tools(text).allowed


@pytest.mark.parametrize("text,target", [
    ("launch myeditor.exe", "myeditor.exe"),
    ("open notepad.exe", "notepad.exe"),
    ("open Editor.app", "Editor.app"),
    ("launch Shortcut.lnk", "Shortcut.lnk"),
    ("please launch NOTEPAD.EXE.", "NOTEPAD.EXE"),
])
def test_desktop_extensions_never_become_browser_urls(text, target):
    from hinaa_api.tools.intent_gate import sanction_tools
    result = sanction_tools(text)
    assert "computer_operator" in result.allowed
    assert "browser_navigate" not in result.allowed
    assert result.parameters["computer_operator"] == {
        "action": "open_application", "target": target,
    }


@pytest.mark.parametrize("text", ["open report.pdf", "launch config.json"])
def test_local_documents_are_not_urls(text):
    from hinaa_api.tools.intent_gate import sanction_tools
    result = sanction_tools(text)
    assert "browser_navigate" not in result.allowed

@pytest.mark.parametrize("text,target", [
    ("open visual studio code", "visual studio code"),
    ("launch google chrome", "google chrome"),
])
def test_multiword_application_names(text, target):
    from hinaa_api.tools.intent_gate import sanction_tools
    result = sanction_tools(text)
    assert result.parameters["computer_operator"] == {"action": "open_application", "target": target}

@pytest.mark.parametrize("target", ["example.com", "example.org", "example.np", "example.in",
    "docs.example.co/path", "http://localhost:8000", "example.dev", "example.gov"])
def test_known_web_addresses(target):
    from hinaa_api.tools.intent_gate import sanction_tools
    result = sanction_tools("open " + target)
    assert "browser_navigate" in result.allowed
    assert "computer_operator" not in result.allowed
