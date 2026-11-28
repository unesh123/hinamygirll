"""GitHub REST Client for HINA OS (Step 8 / Phase 16).

Provides repository queries, pull requests, issue creation, and commit status checks
using personal access tokens stored securely in the Windows Keyring CredentialStore.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Optional
import httpx

from ..errors import HinaaError
from ..security.credential_store import get_credential_store, mask_secret

logger = logging.getLogger("hinaa.integrations.github")

API_BASE = "https://api.github.com"
_REPO_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class GitHubClient:
    """Async GitHub API client using keyring-backed PAT credentials."""

    def __init__(self, token: Optional[str] = None, transport: Optional[httpx.AsyncBaseTransport] = None) -> None:
        self._explicit_token = token
        self._transport = transport

    def get_token(self) -> str:
        """Resolve token from parameter, CredentialStore (Keyring), or environment."""
        if self._explicit_token:
            return self._explicit_token

        store = get_credential_store()
        token = store.get_secret("HINA_GITHUB_KEY") or store.get_secret("GITHUB_TOKEN")
        if not token or not token.strip():
            raise HinaaError(
                "GITHUB_NOT_CONFIGURED",
                "GitHub token is not configured in Windows Keyring or environment (set HINA_GITHUB_KEY or GITHUB_TOKEN).",
                400,
                True,
            )
        return token.strip()

    def _headers(self) -> dict[str, str]:
        token = self.get_token()
        return {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "HINA-OS/0.3.0",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        json_data: Optional[dict[str, Any]] = None,
    ) -> Any:
        url = f"{API_BASE}{path}" if path.startswith("/") else f"{API_BASE}/{path}"
        headers = self._headers()

        async with httpx.AsyncClient(timeout=20.0, transport=self._transport, headers=headers) as client:
            try:
                resp = await client.request(method, url, params=params, json=json_data)
            except httpx.HTTPError as exc:
                raise HinaaError("GITHUB_REQUEST_FAILED", f"GitHub HTTP connection error: {exc}", 502, True) from exc

            if resp.status_code == 401:
                masked = mask_secret(self.get_token())
                raise HinaaError("GITHUB_UNAUTHORIZED", f"GitHub rejected token ({masked}). Check permissions.", 401, True)
            if resp.status_code == 404:
                raise HinaaError("GITHUB_NOT_FOUND", f"GitHub resource not found at {path}.", 404, False)
            if resp.status_code >= 400:
                raise HinaaError(
                    "GITHUB_ERROR",
                    f"GitHub API error HTTP {resp.status_code}: {resp.text[:200]}",
                    resp.status_code if resp.status_code < 500 else 502,
                    True,
                )

            return resp.json() if resp.content else None

    async def check_health(self) -> dict[str, Any]:
        """Probe token validity using the cheap /rate_limit endpoint."""
        try:
            data = await self._request("GET", "/rate_limit")
            rate = data.get("rate", {})
            return {
                "ok": True,
                "limit": rate.get("limit"),
                "remaining": rate.get("remaining"),
                "reset": rate.get("reset"),
            }
        except HinaaError as err:
            return {"ok": False, "error": str(err.message)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    async def list_repos(self, max_pages: int = 2, per_page: int = 30) -> list[dict[str, Any]]:
        """List repositories accessible to the token."""
        repos = []
        for page in range(1, max_pages + 1):
            batch = await self._request(
                "GET",
                "/user/repos",
                params={"page": page, "per_page": per_page, "sort": "updated"},
            )
            if not batch or not isinstance(batch, list):
                break
            for r in batch:
                repos.append({
                    "full_name": r.get("full_name"),
                    "name": r.get("name"),
                    "private": bool(r.get("private")),
                    "description": r.get("description"),
                    "default_branch": r.get("default_branch"),
                    "html_url": r.get("html_url"),
                    "updated_at": r.get("updated_at"),
                })
            if len(batch) < per_page:
                break
        return repos

    async def get_repo(self, owner_repo: str) -> dict[str, Any]:
        """Fetch repository details."""
        if not _REPO_PATTERN.match(owner_repo):
            raise HinaaError("GITHUB_INVALID_REPO", f"Repository '{owner_repo}' must be in 'owner/repo' format.", 400, False)
        data = await self._request("GET", f"/repos/{owner_repo}")
        return {
            "full_name": data.get("full_name"),
            "description": data.get("description"),
            "stars": data.get("stargazers_count", 0),
            "forks": data.get("forks_count", 0),
            "open_issues": data.get("open_issues_count", 0),
            "default_branch": data.get("default_branch"),
            "private": bool(data.get("private")),
        }

    async def list_pull_requests(self, owner_repo: str, state: str = "open", per_page: int = 30) -> list[dict[str, Any]]:
        """List pull requests for a repository."""
        if not _REPO_PATTERN.match(owner_repo):
            raise HinaaError("GITHUB_INVALID_REPO", f"Repository '{owner_repo}' must be in 'owner/repo' format.", 400, False)
        data = await self._request(
            "GET",
            f"/repos/{owner_repo}/pulls",
            params={"state": state, "per_page": per_page},
        )
        if not isinstance(data, list):
            return []
        return [
            {
                "number": pr.get("number"),
                "title": pr.get("title"),
                "state": pr.get("state"),
                "html_url": pr.get("html_url"),
                "created_at": pr.get("created_at"),
                "user": (pr.get("user") or {}).get("login"),
            }
            for pr in data
        ]

    async def create_issue(
        self,
        owner_repo: str,
        title: str,
        body: str,
        labels: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        """Create a new issue on the specified repository."""
        if not _REPO_PATTERN.match(owner_repo):
            raise HinaaError("GITHUB_INVALID_REPO", f"Repository '{owner_repo}' must be in 'owner/repo' format.", 400, False)
        payload: dict[str, Any] = {"title": title, "body": body}
        if labels:
            payload["labels"] = labels

        data = await self._request("POST", f"/repos/{owner_repo}/issues", json_data=payload)
        return {
            "number": data.get("number"),
            "title": data.get("title"),
            "html_url": data.get("html_url"),
            "state": data.get("state"),
        }

    async def get_commit_status(self, owner_repo: str, ref: str) -> dict[str, Any]:
        """Get combined status for a given commit SHA or branch ref."""
        if not _REPO_PATTERN.match(owner_repo):
            raise HinaaError("GITHUB_INVALID_REPO", f"Repository '{owner_repo}' must be in 'owner/repo' format.", 400, False)
        data = await self._request("GET", f"/repos/{owner_repo}/commits/{ref}/status")
        return {
            "state": data.get("state"),
            "total_count": data.get("total_count", 0),
            "statuses": [
                {
                    "context": s.get("context"),
                    "state": s.get("state"),
                    "description": s.get("description"),
                }
                for s in data.get("statuses", [])
            ],
        }
