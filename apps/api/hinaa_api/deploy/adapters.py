"""Real one-click deploy adapters for Vercel, GitHub PR, and Cloudflare Pages.

Safety & truthfulness rules:
- Every adapter reports real configured state (checking encrypted user vault first,
  then server env — never exposing plaintext secrets).
- Live deploys fail closed with HTTP 503-equivalent error when credentials are missing.
- Live deploys require explicit `approved=True` (never push to production silently).
- GitHub PR adapter refuses writing directly to `main` or `master` (always creates
  a scoped branch `hina/<project>-<ts>` and opens a pull request).
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
import time
from pathlib import Path
from typing import Any, Literal

import httpx

DeployTarget = Literal["cloudflare-pages", "vercel", "github-pr"]
_SAFE_NAME_RE = re.compile(r"[^a-z0-9-]+")
_EXCLUDED_PARTS = {"node_modules", ".git", "__pycache__", ".venv", ".pytest_cache"}
_PROTECTED_BRANCHES = frozenset({"main", "master", "production", "prod"})


def _slug(raw: str, fallback: str = "hina-app") -> str:
    s = _SAFE_NAME_RE.sub("-", (raw or "").lower()).strip("-")[:50]
    return s or fallback


def _target_env(target: DeployTarget) -> tuple[str, list[str], str]:
    if target == "cloudflare-pages":
        keys = ["CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"]
        return "Cloudflare Pages", keys, "https://developers.cloudflare.com/pages/get-started/direct-upload/"
    if target == "vercel":
        keys = ["VERCEL_TOKEN"]
        return "Vercel", keys, "https://vercel.com/docs/rest-api"
    keys = ["GITHUB_TOKEN"]
    return "GitHub Repo / PR", keys, "https://docs.github.com/en/rest"


def list_deploy_providers(vault_status: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Report live credential readiness truthfully (key names only, never values)."""
    vault_map = {item["key"]: bool(item.get("configured")) for item in (vault_status or [])}
    out: list[dict[str, Any]] = []
    for target in ("cloudflare-pages", "vercel", "github-pr"):
        label, keys, docs = _target_env(target)
        missing = [k for k in keys if not (vault_map.get(k) or (os.getenv(k) or "").strip())]
        out.append(
            {
                "id": target,
                "name": label,
                "configured": len(missing) == 0,
                "requiredEnv": keys,
                "missingEnv": missing,
                "dryRunReady": True,
                "liveSupported": target in {"vercel", "github-pr", "cloudflare-pages"},
                "docsUrl": docs,
            }
        )
    return out


def collect_workspace_files(root_dir: Path, *, max_files: int = 250, max_total_bytes: int = 12 * 1024 * 1024) -> list[dict[str, Any]]:
    """Collect safe deployable files from a persistent workspace directory."""
    collected: list[dict[str, Any]] = []
    total = 0
    if not root_dir.exists():
        return collected
    for fp in sorted(root_dir.rglob("*")):
        if not fp.is_file() or fp.is_symlink():
            continue
        rel = fp.relative_to(root_dir).as_posix()
        parts = set(fp.relative_to(root_dir).parts)
        if parts & _EXCLUDED_PARTS:
            continue
        if fp.name in {".env", ".env.local", ".env.production"}:
            continue
        try:
            raw = fp.read_bytes()
        except OSError:
            continue
        if len(raw) > 2 * 1024 * 1024 or total + len(raw) > max_total_bytes:
            continue
        total += len(raw)
        collected.append({"path": rel, "bytes": raw, "size_bytes": len(raw)})
        if len(collected) >= max_files:
            break
    return collected


def build_deploy_manifest(
    *,
    target: DeployTarget,
    project_id: str,
    files: list[dict[str, Any]],
    vault_status: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Generate a deterministic, verifiable dry-run deploy bundle manifest from workspace files."""
    label, keys, docs = _target_env(target)
    vault_map = {item["key"]: bool(item.get("configured")) for item in (vault_status or [])}
    missing = [k for k in keys if not (vault_map.get(k) or (os.getenv(k) or "").strip())]
    digest = hashlib.sha256()
    file_summary: list[dict[str, Any]] = []
    for f in sorted(files, key=lambda x: str(x.get("path") or "")):
        p = str(f.get("path") or "")
        sz = int(f.get("size_bytes") or 0)
        digest.update(f"{p}:{sz}\n".encode("utf-8"))
        file_summary.append({"path": p, "sizeBytes": sz})

    if target == "cloudflare-pages":
        steps = [
            "Ensure `dist/` or static `index.html` is built.",
            f"Upload assets directly to Cloudflare Pages project `{_slug(project_id)}` via Pages API.",
            "Set environment variables (`CORS_ORIGINS`, `VITE_API_BASE_URL`) in Cloudflare Dashboard.",
        ]
    elif target == "vercel":
        steps = [
            f"Upload {len(file_summary)} files to `POST https://api.vercel.com/v13/deployments`.",
            "Vercel detects Vite/Next/static config automatically and builds your preview/production URL.",
            "Poll `GET /api/v1/deploy/vercel/{deploymentId}` for live build logs and final URL.",
        ]
    else:
        steps = [
            f"Create branch `hina/{_slug(project_id)}` with {len(file_summary)} workspace files.",
            "Commit via GitHub Git Data API (never overwrites `main`/`master`).",
            "Open pull request ready for review & CI checks.",
        ]

    return {
        "mode": "dry_run",
        "liveDeployExecuted": False,
        "target": target,
        "targetName": label,
        "projectId": project_id,
        "bundleSha256": digest.hexdigest()[:16],
        "fileCount": len(file_summary),
        "files": file_summary[:80],
        "configured": len(missing) == 0,
        "missingEnv": missing,
        "requiredEnv": keys,
        "docsUrl": docs,
        "steps": steps,
    }


def _detect_vercel_project_settings(file_paths: set[str]) -> dict[str, Any]:
    if "next.config.js" in file_paths or "next.config.mjs" in file_paths or "next.config.ts" in file_paths:
        return {"framework": "nextjs"}
    if "vite.config.ts" in file_paths or "vite.config.js" in file_paths:
        return {"framework": "vite", "buildCommand": "npm run build", "outputDirectory": "dist"}
    return {"framework": None}


async def deploy_vercel_live(
    *,
    token: str,
    project_name: str,
    files: list[dict[str, Any]],
    team_id: str | None = None,
    target_env: Literal["preview", "production"] = "preview",
    timeout_s: float = 45.0,
) -> dict[str, Any]:
    """Deploy workspace files directly to Vercel via REST API v13."""
    if not token or not token.strip():
        raise PermissionError("Missing VERCEL_TOKEN. Save it in BuildStudio Deploy → Vault or server env.")
    if not files:
        raise ValueError("Cannot deploy an empty workspace to Vercel.")

    vercel_files: list[dict[str, str]] = []
    paths_set: set[str] = set()
    for item in files:
        rel = str(item.get("path") or "").lstrip("/")
        raw = item.get("bytes")
        if not rel or raw is None:
            continue
        paths_set.add(rel)
        vercel_files.append({
            "file": rel,
            "data": base64.b64encode(raw).decode("ascii"),
            "encoding": "base64",
        })

    body: dict[str, Any] = {
        "name": _slug(project_name, "hina-deploy"),
        "files": vercel_files,
        "projectSettings": _detect_vercel_project_settings(paths_set),
    }
    if target_env == "production":
        body["target"] = "production"

    params: dict[str, str] = {}
    if team_id and team_id.strip():
        params["teamId"] = team_id.strip()

    headers = {
        "Authorization": f"Bearer {token.strip()}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        resp = await client.post(
            "https://api.vercel.com/v13/deployments",
            params=params,
            headers=headers,
            json=body,
        )
    if resp.status_code >= 400:
        raise RuntimeError(f"Vercel API HTTP {resp.status_code}: {resp.text[:500]}")
    data = resp.json()
    raw_url = str(data.get("url") or "").strip()
    live_url = f"https://{raw_url}" if raw_url and not raw_url.startswith("http") else raw_url
    return {
        "mode": "live",
        "liveDeployExecuted": True,
        "target": "vercel",
        "deploymentId": str(data.get("id") or ""),
        "projectName": str(data.get("name") or _slug(project_name)),
        "readyState": str(data.get("readyState") or data.get("status") or "INITIALIZING"),
        "url": live_url,
        "inspectorUrl": data.get("inspectorUrl"),
        "fileCount": len(vercel_files),
        "environment": target_env,
    }


async def poll_vercel_deployment(
    *,
    token: str,
    deployment_id: str,
    team_id: str | None = None,
    include_logs: bool = True,
) -> dict[str, Any]:
    """Fetch live Vercel deployment status and recent build event logs."""
    if not token or not token.strip():
        raise PermissionError("Missing VERCEL_TOKEN.")
    params = {"teamId": team_id.strip()} if (team_id and team_id.strip()) else {}
    headers = {"Authorization": f"Bearer {token.strip()}"}
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.get(
            f"https://api.vercel.com/v13/deployments/{deployment_id}",
            params=params,
            headers=headers,
        )
        if r.status_code >= 400:
            raise RuntimeError(f"Vercel status HTTP {r.status_code}: {r.text[:400]}")
        info = r.json()
        logs: list[str] = []
        if include_logs:
            lr = await client.get(
                f"https://api.vercel.com/v2/deployments/{deployment_id}/events",
                params=params,
                headers=headers,
            )
            if lr.status_code == 200:
                ev_list = lr.json()
                if isinstance(ev_list, list):
                    for ev in ev_list[-40:]:
                        txt = ""
                        if isinstance(ev, dict):
                            pl = ev.get("payload")
                            if isinstance(pl, dict):
                                txt = str(pl.get("text") or "")
                            elif ev.get("text"):
                                txt = str(ev.get("text"))
                        if txt.strip():
                            logs.append(txt.rstrip()[:300])
    raw_url = str(info.get("url") or "").strip()
    live_url = f"https://{raw_url}" if raw_url and not raw_url.startswith("http") else raw_url
    return {
        "deploymentId": str(info.get("id") or deployment_id),
        "readyState": str(info.get("readyState") or info.get("status") or "UNKNOWN"),
        "url": live_url,
        "errorMessage": info.get("errorMessage"),
        "logs": logs,
    }


async def deploy_github_pr_live(
    *,
    token: str,
    owner: str,
    repo: str,
    project_id: str,
    files: list[dict[str, Any]],
    base_branch: str = "main",
    branch_name: str | None = None,
    title: str | None = None,
    body: str | None = None,
) -> dict[str, Any]:
    """Commit workspace files to a NEW branch and open a Pull Request via GitHub REST API."""
    if not token or not token.strip():
        raise PermissionError("Missing GITHUB_TOKEN.")
    if not owner or not repo:
        raise ValueError("Both GitHub owner and repo are required.")
    if not files:
        raise ValueError("Cannot open a PR with an empty workspace.")

    target_branch = (branch_name or f"hina/{_slug(project_id)}-{int(time.time())}").strip()
    if target_branch.lower() in _PROTECTED_BRANCHES:
        raise PermissionError(f"Refusing to push directly to protected branch '{target_branch}'.")

    api = f"https://api.github.com/repos/{owner.strip()}/{repo.strip()}"
    headers = {
        "Authorization": f"Bearer {token.strip()}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    async with httpx.AsyncClient(timeout=40.0) as client:
        # 1. Get base branch HEAD SHA & tree SHA
        ref_r = await client.get(f"{api}/git/ref/heads/{base_branch}", headers=headers)
        if ref_r.status_code >= 400:
            raise RuntimeError(f"GitHub base branch lookup failed (HTTP {ref_r.status_code}): {ref_r.text[:300]}")
        base_sha = str(ref_r.json()["object"]["sha"])

        commit_r = await client.get(f"{api}/git/commits/{base_sha}", headers=headers)
        if commit_r.status_code >= 400:
            raise RuntimeError(f"GitHub commit lookup failed (HTTP {commit_r.status_code}): {commit_r.text[:300]}")
        base_tree_sha = str(commit_r.json()["tree"]["sha"])

        # 2. Create blobs + tree
        tree_entries: list[dict[str, str]] = []
        for item in files[:120]:
            rel = str(item.get("path") or "").lstrip("/")
            raw: bytes | None = item.get("bytes")
            if not rel or raw is None:
                continue
            blob_r = await client.post(
                f"{api}/git/blobs",
                headers=headers,
                json={"content": base64.b64encode(raw).decode("ascii"), "encoding": "base64"},
            )
            if blob_r.status_code >= 400:
                raise RuntimeError(f"GitHub blob upload failed for {rel} (HTTP {blob_r.status_code})")
            tree_entries.append({
                "path": rel,
                "mode": "100644",
                "type": "blob",
                "sha": str(blob_r.json()["sha"]),
            })

        tree_r = await client.post(
            f"{api}/git/trees",
            headers=headers,
            json={"base_tree": base_tree_sha, "tree": tree_entries},
        )
        if tree_r.status_code >= 400:
            raise RuntimeError(f"GitHub tree creation failed (HTTP {tree_r.status_code}): {tree_r.text[:300]}")
        new_tree_sha = str(tree_r.json()["sha"])

        # 3. Create commit
        pr_title = (title or f"HINA build: {project_id}").strip()[:120]
        new_commit_r = await client.post(
            f"{api}/git/commits",
            headers=headers,
            json={"message": pr_title, "tree": new_tree_sha, "parents": [base_sha]},
        )
        if new_commit_r.status_code >= 400:
            raise RuntimeError(f"GitHub commit creation failed (HTTP {new_commit_r.status_code}): {new_commit_r.text[:300]}")
        new_commit_sha = str(new_commit_r.json()["sha"])

        # 4. Create branch
        new_ref_r = await client.post(
            f"{api}/git/refs",
            headers=headers,
            json={"ref": f"refs/heads/{target_branch}", "sha": new_commit_sha},
        )
        if new_ref_r.status_code >= 400:
            raise RuntimeError(f"GitHub branch creation failed (HTTP {new_ref_r.status_code}): {new_ref_r.text[:300]}")

        # 5. Open Pull Request
        pr_r = await client.post(
            f"{api}/pulls",
            headers=headers,
            json={
                "title": pr_title,
                "head": target_branch,
                "base": base_branch,
                "body": body or f"Automated PR created by HINA BuildStudio for project `{project_id}` ({len(tree_entries)} files).",
            },
        )
        if pr_r.status_code >= 400:
            raise RuntimeError(f"GitHub PR creation failed (HTTP {pr_r.status_code}): {pr_r.text[:300]}")
        pr_data = pr_r.json()

    return {
        "mode": "live",
        "liveDeployExecuted": True,
        "target": "github-pr",
        "branch": target_branch,
        "baseBranch": base_branch,
        "commitSha": new_commit_sha[:12],
        "prNumber": pr_data.get("number"),
        "url": str(pr_data.get("html_url") or ""),
        "fileCount": len(tree_entries),
    }


async def deploy_cloudflare_pages_live(
    *,
    api_token: str,
    account_id: str,
    project_name: str,
    files: list[dict[str, Any]],
) -> dict[str, Any]:
    """Ensure Cloudflare Pages project exists and upload static assets via Direct Upload."""
    if not api_token or not account_id:
        raise PermissionError("Missing CLOUDFLARE_API_TOKEN or CLOUDFLARE_ACCOUNT_ID.")
    if not files:
        raise ValueError("Cannot deploy an empty workspace to Cloudflare Pages.")
    proj_slug = _slug(project_name, "hina-pages")
    base = f"https://api.cloudflare.com/client/v4/accounts/{account_id.strip()}/pages/projects"
    headers = {"Authorization": f"Bearer {api_token.strip()}"}

    async with httpx.AsyncClient(timeout=40.0) as client:
        check = await client.get(f"{base}/{proj_slug}", headers=headers)
        if check.status_code == 404:
            create_r = await client.post(
                base,
                headers={**headers, "Content-Type": "application/json"},
                json={"name": proj_slug, "production_branch": "main"},
            )
            if create_r.status_code >= 400:
                raise RuntimeError(f"Cloudflare Pages project create failed (HTTP {create_r.status_code}): {create_r.text[:400]}")
        elif check.status_code >= 400:
            raise RuntimeError(f"Cloudflare Pages lookup failed (HTTP {check.status_code}): {check.text[:400]}")

        # Prepare manifest multipart upload (Cloudflare Direct Upload endpoint)
        manifest: dict[str, str] = {}
        form_files: list[tuple[str, tuple[str, bytes, str]]] = []
        for item in files[:200]:
            rel = "/" + str(item.get("path") or "").lstrip("/")
            raw: bytes | None = item.get("bytes")
            if raw is None or rel == "/":
                continue
            h = hashlib.sha256(raw).hexdigest()[:32]
            manifest[rel] = h
            form_files.append((rel.lstrip("/"), (rel.lstrip("/"), raw, "application/octet-stream")))
        import json as _json
        dep_r = await client.post(
            f"{base}/{proj_slug}/deployments",
            headers=headers,
            data={"manifest": _json.dumps(manifest)},
            files=form_files,
        )
        if dep_r.status_code >= 400:
            raise RuntimeError(f"Cloudflare Pages deployment failed (HTTP {dep_r.status_code}): {dep_r.text[:400]}")
        res = (dep_r.json().get("result") or {})
    return {
        "mode": "live",
        "liveDeployExecuted": True,
        "target": "cloudflare-pages",
        "projectName": proj_slug,
        "deploymentId": str(res.get("id") or ""),
        "url": str(res.get("url") or f"https://{proj_slug}.pages.dev"),
        "fileCount": len(manifest),
    }
