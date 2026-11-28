import pytest
import httpx
from hinaa_api.integrations.github_client import GitHubClient
from hinaa_api.security.credential_store import get_credential_store
from hinaa_api.errors import HinaaError


def mock_github_transport(handler):
    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_github_token_resolution():
    store = get_credential_store()
    store.store_secret("HINA_GITHUB_KEY", "ghp_mocktest1234567890abcdef")

    client = GitHubClient()
    assert client.get_token() == "ghp_mocktest1234567890abcdef"


@pytest.mark.asyncio
async def test_github_check_health():
    def handler(request: httpx.Request):
        assert request.url.path == "/rate_limit"
        assert request.headers["authorization"] == "Bearer ghp_valid123"
        return httpx.Response(200, json={"rate": {"limit": 5000, "remaining": 4990, "reset": 1700000000}})

    client = GitHubClient(token="ghp_valid123", transport=mock_github_transport(handler))
    health = await client.check_health()
    assert health["ok"] is True
    assert health["remaining"] == 4990


@pytest.mark.asyncio
async def test_github_list_repos():
    def handler(request: httpx.Request):
        assert request.url.path == "/user/repos"
        return httpx.Response(
            200,
            json=[
                {
                    "full_name": "owner/hina-os",
                    "name": "hina-os",
                    "private": True,
                    "description": "Local AI OS",
                    "default_branch": "main",
                    "html_url": "https://github.com/owner/hina-os",
                    "updated_at": "2026-11-24T00:00:00Z",
                }
            ],
        )

    client = GitHubClient(token="ghp_valid123", transport=mock_github_transport(handler))
    repos = await client.list_repos(max_pages=1)
    assert len(repos) == 1
    assert repos[0]["full_name"] == "owner/hina-os"
    assert repos[0]["private"] is True


@pytest.mark.asyncio
async def test_github_invalid_repo_name():
    client = GitHubClient(token="ghp_valid123")
    with pytest.raises(HinaaError) as exc_info:
        await client.get_repo("invalid-repo-format")
    assert exc_info.value.code == "GITHUB_INVALID_REPO"


@pytest.mark.asyncio
async def test_github_create_issue():
    def handler(request: httpx.Request):
        assert request.url.path == "/repos/org/repo/issues"
        assert request.method == "POST"
        return httpx.Response(
            201,
            json={"number": 42, "title": "New Bug", "html_url": "https://github.com/org/repo/issues/42", "state": "open"},
        )

    client = GitHubClient(token="ghp_valid123", transport=mock_github_transport(handler))
    issue = await client.create_issue("org/repo", "New Bug", "Body description", ["bug"])
    assert issue["number"] == 42
    assert issue["state"] == "open"


@pytest.mark.asyncio
async def test_github_unauthorized_masks_token():
    def handler(request: httpx.Request):
        return httpx.Response(401, json={"message": "Bad credentials"})

    client = GitHubClient(token="ghp_secret_token_12345", transport=mock_github_transport(handler))
    with pytest.raises(HinaaError) as exc_info:
        await client.list_repos()
    assert exc_info.value.code == "GITHUB_UNAUTHORIZED"
    # Ensure raw secret is not leaked in error message
    assert "ghp_secret_token_12345" not in str(exc_info.value.message)
    assert "ghp_se...2345" in str(exc_info.value.message)
