def test_feedback_is_not_an_application_launch():
    from hinaa_api.tools.intent_gate import sanction_tools

    for text in ("i thiught you will understnd automatically adn also start orking liek an ai agent but you are just replying rndomly hina .",
                 "start rendering the video", "run the tests", "start working"):
        assert "computer_operator" not in sanction_tools(text).allowed
    for text in ("open notepad", "open netflix", "launch test-editor", "launch myeditor.exe", "open theapp application"):
        assert "computer_operator" in sanction_tools(text).allowed
