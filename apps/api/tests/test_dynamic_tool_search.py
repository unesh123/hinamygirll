import pytest
from starlette.testclient import TestClient

from hinaa_api.config import Settings
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.main import create_app
from hinaa_api.cognitive.tool_search import (
    ToolSearchEngine,
    infer_category,
    get_tool_search_engine,
)
from hinaa_api.tools.registry import ToolDefinition, registry


@pytest.fixture(scope="module")
def app_client():
    settings = Settings(
        provider_mode="auto",
        claude_api_key="sk-test",
        gemini_api_key="test",
        api_token="test",
        auth_mode="dev",
        workspace_root=".",
    )
    app = create_app(settings)
    return TestClient(app)



def test_category_inference():
    assert infer_category("read_file", "Reads file contents from disk") == "file_system"
    assert infer_category("terminal_execute", "Executes command in shell") == "terminal"
    assert infer_category("browser_open", "Opens a web page") == "browser"
    assert infer_category("desktop_focus", "Focuses an app window") == "desktop"
    assert infer_category("mcp__github__create_issue", "Creates issue", server="github") == "mcp"
    assert infer_category("custom_utility", "Miscellaneous tool") == "general"


def test_tool_catalog_indexing():
    engine = ToolSearchEngine()
    catalog = engine.get_catalog()
    assert len(catalog) > 0

    tool_names = [t.name for t in catalog]
    # Check core tools are indexed
    assert "read_file" in tool_names or "write_file" in tool_names or len(tool_names) >= 5

    # Check properties
    first = catalog[0]
    assert first.name
    assert first.category
    assert isinstance(first.parameters, dict)


def test_tool_search_scoring_and_filters():
    engine = ToolSearchEngine()

    # Search by exact name
    results = engine.search(query="read_file", limit=5)
    assert len(results) > 0
    top = results[0]
    assert "read_file" in top["name"] or top["score"] > 0

    # Search by category filter
    fs_results = engine.search(query="", category="file_system", limit=10)
    for res in fs_results:
        assert res["category"] == "file_system"

    # Search with limit
    limited = engine.search(query="", limit=2)
    assert len(limited) <= 2


def test_dynamic_mcp_loading_fallback():
    engine = ToolSearchEngine()
    # Missing server should safely return False without crashing
    success = engine.load_mcp_tool_on_demand("non_existent_server", "sample_tool")
    assert success is False


def test_tool_catalog_and_search_endpoints(app_client):
    token = get_hina_token(create=False)
    headers = {"X-HINA-Token": token}

    # 1. Unauthenticated request is rejected
    res_unauth = app_client.get("/v1/tools/catalog")
    assert res_unauth.status_code == 401

    # 2. Catalog endpoint
    res_cat = app_client.get("/v1/tools/catalog", headers=headers)
    assert res_cat.status_code == 200
    data_cat = res_cat.json()
    assert data_cat["ok"] is True
    assert data_cat["total"] > 0
    assert len(data_cat["tools"]) > 0

    # 3. Search endpoint
    res_search = app_client.post(
        "/v1/tools/search",
        headers=headers,
        json={"query": "file", "limit": 5},
    )
    assert res_search.status_code == 200
    data_search = res_search.json()
    assert data_search["ok"] is True
    assert data_search["query"] == "file"
    assert isinstance(data_search["tools"], list)

    # 4. Dynamic MCP load missing server 404
    res_mcp = app_client.post(
        "/v1/mcp/load-tool",
        headers=headers,
        json={"server_name": "unknown_server", "tool_name": "foo"},
    )
    assert res_mcp.status_code == 404

