"""Offline model with real API and persistence, for browser verification only."""
import os
from hinaa_api.main import app
from hinaa_api.agency import get_agency_runtime
from hinaa_api.intelligence.heartbeat import heartbeat_daemon
get_agency_runtime().start=lambda:None
heartbeat_daemon.start=lambda:None
if os.environ.get("HINAA_UI_TEST_PAID_SEARCH") == "1":
    from tests.test_p1e_chat_loop import OneToolModel
    from hinaa_api.tools.registry import registry

    app.state.settings.web_search_provider = "exa"
    app.state.settings.agent_tool_cost_bounds = {"web_search": 0.01}
    app.state.service.router.mock_llm = OneToolModel("web_search", {"query": "memory architecture"})

    async def offline_approved_search(arguments):
        return {"provider": "offline-browser-fixture", "sources": [
            {"title": "Offline approved fixture", "url": "https://example.org", "snippet": "Approval wiring test only."}
        ]}

    registry._handlers["web_search"] = offline_approved_search

import uvicorn
uvicorn.run(app,host="127.0.0.1",port=int(os.environ.get("HINAA_UI_TEST_PORT","8017")),
            log_level="warning",access_log=False)
