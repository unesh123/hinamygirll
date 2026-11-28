import pytest
import shutil
import tempfile
from pathlib import Path
from fastapi.testclient import TestClient

from hinaa_api.cognitive.project_memory import (
    ProjectMemoryItem,
    ProjectMemoryStore,
)
from hinaa_api.config import Settings
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.main import create_app


@pytest.fixture
def temp_workspace():
    td = tempfile.mkdtemp(prefix="hina_test_mem_")
    yield Path(td)
    shutil.rmtree(td, ignore_errors=True)


def test_project_memory_crud_and_disk_persistence(temp_workspace):
    """Verify ProjectMemoryStore saves records as durable JSON files and handles full CRUD."""
    store = ProjectMemoryStore(workspace_root=str(temp_workspace))

    # 1. Add item
    item = store.add_item(
        category="architecture",
        title="Event Bus Architecture",
        content="Use typed event bus for all streaming turn events.",
        tags=["event_bus", "streaming", "sse"],
        pinned=True,
    )
    assert item.id.startswith("mem_")
    assert item.category == "architecture"
    assert item.title == "Event Bus Architecture"
    assert item.pinned is True

    # Verify JSON file on disk
    fpath = temp_workspace / ".hina" / "memory" / f"{item.id}.json"
    assert fpath.exists()
    assert "Event Bus Architecture" in fpath.read_text(encoding="utf-8")

    # 2. Get item
    retrieved = store.get_item(item.id)
    assert retrieved is not None
    assert retrieved.id == item.id
    assert retrieved.content == item.content

    # 3. Update item
    updated = store.update_item(
        item.id,
        content="Updated: typed SSE event bus with strict message validation.",
        tags=["event_bus", "sse", "validation"],
    )
    assert updated is not None
    assert "strict message validation" in updated.content
    assert "validation" in updated.tags
    assert "strict message validation" in fpath.read_text(encoding="utf-8")

    # 4. List items
    items = store.list_items()
    assert len(items) == 1
    assert items[0].id == item.id

    # 5. Delete item
    deleted = store.delete_item(item.id)
    assert deleted is True
    assert not fpath.exists()
    assert store.get_item(item.id) is None


def test_project_memory_search_and_prompt_compilation(temp_workspace):
    """Verify search relevance scoring and prompt block assembly."""
    store = ProjectMemoryStore(workspace_root=str(temp_workspace))

    store.add_item(
        category="security",
        title="Path Sandbox Mitigations",
        content="Strict canonical path verification prevents traversal.",
        tags=["sandbox", "security"],
        pinned=True,
    )
    store.add_item(
        category="convention",
        title="Frontend Component Guidelines",
        content="Use Lucide icons, Tailwind, and React Aria attributes.",
        tags=["ui", "react", "tailwind"],
    )
    store.add_item(
        category="decision",
        title="Sub2API Gateway for Claude",
        content="Use https://api.mwapi.dev/v1 for Claude Sonnet 4.6.",
        tags=["claude", "llm", "sub2api"],
    )

    # Search for "sandbox"
    results = store.search("sandbox")
    assert len(results) >= 1
    assert results[0].title == "Path Sandbox Mitigations"

    # Search for "claude sub2api"
    results_claude = store.search("claude sub2api")
    assert any("Sub2API Gateway" in r.title for r in results_claude)

    # Prompt compilation
    prompt_block = store.compile_prompt_block(query="sandbox", max_items=2)
    assert "<project_knowledge>" in prompt_block
    assert "</project_knowledge>" in prompt_block
    assert "Path Sandbox Mitigations" in prompt_block


def test_project_memory_rest_endpoints(temp_workspace):
    """Verify REST API endpoints for project memory."""
    settings = Settings(
        provider_mode="auto",
        claude_api_key="sk-test",
        gemini_api_key="test",
        api_token="test",
        auth_mode="dev",
        workspace_root=str(temp_workspace),
    )
    app = create_app(settings)
    client = TestClient(app)
    token = get_hina_token(create=False)
    headers = {"X-HINA-Token": token}

    # 1. POST /v1/project/memory
    r_create = client.post(
        "/v1/project/memory",
        json={
            "category": "convention",
            "title": "TypeScript Strict Mode",
            "content": "Always enable noImplicitAny and strictNullChecks.",
            "tags": ["typescript", "standards"],
            "pinned": True,
        },
        headers=headers,
    )
    assert r_create.status_code == 200
    item_id = r_create.json()["item"]["id"]

    # 2. GET /v1/project/memory
    r_list = client.get("/v1/project/memory", headers=headers)
    assert r_list.status_code == 200
    assert r_list.json()["count"] >= 1

    # 3. GET /v1/project/memory/{id}
    r_get = client.get(f"/v1/project/memory/{item_id}", headers=headers)
    assert r_get.status_code == 200
    assert r_get.json()["item"]["title"] == "TypeScript Strict Mode"

    # 4. PUT /v1/project/memory/{id}
    r_put = client.put(
        f"/v1/project/memory/{item_id}",
        json={"content": "Updated rule: strict mode is mandatory for all apps/web and apps/api."},
        headers=headers,
    )
    assert r_put.status_code == 200
    assert "mandatory" in r_put.json()["item"]["content"]

    # 5. POST /v1/project/memory/search
    r_search = client.post(
        "/v1/project/memory/search",
        json={"query": "TypeScript strict", "limit": 5},
        headers=headers,
    )
    assert r_search.status_code == 200
    assert len(r_search.json()["results"]) >= 1

    # 6. DELETE /v1/project/memory/{id}
    r_del = client.delete(f"/v1/project/memory/{item_id}", headers=headers)
    assert r_del.status_code == 200
    assert r_del.json()["ok"] is True

    # 7. Blocked without auth token
    r_unauth = client.get("/v1/project/memory")
    assert r_unauth.status_code == 401
