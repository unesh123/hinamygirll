"""One-click deploy adapters (dry-run ready; fail-closed without real cloud tokens).

Reports exact configured state truthfully for Cloudflare Pages, Vercel, and
GitHub Repo/PR, generates deterministic deploy manifests/checksums locally,
and never fakes a live public URL when credentials are missing.
"""

from __future__ import annotations

import hashlib
import os
from typing import Any, Literal

DeployTarget = Literal["cloudflare-pages", "vercel", "github-pr"]


def _target_env(target: DeployTarget) -> tuple[str, list[str], str]:
    if target == "cloudflare-pages":
        keys = ["CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"]
        return "Cloudflare Pages", keys, "https://developers.cloudflare.com/pages/get-started/direct-upload/"
    if target == "vercel":
        keys = ["VERCEL_TOKEN"]
        return "Vercel", keys, "https://vercel.com/docs/rest-api"
    keys = ["GITHUB_TOKEN"]
    return "GitHub Repo / PR", keys, "https://docs.github.com/en/rest"


def list_deploy_providers() -> list[dict[str, Any]]:
    """Report live credential readiness truthfully (key names only, never values)."""
    out: list[dict[str, Any]] = []
    for target in ("cloudflare-pages", "vercel", "github-pr"):
        label, keys, docs = _target_env(target)
        missing = [k for k in keys if not (os.getenv(k) or "").strip()]
        out.append(
            {
                "id": target,
                "name": label,
                "configured": len(missing) == 0,
                "requiredEnv": keys,
                "missingEnv": missing,
                "dryRunReady": True,
                "docsUrl": docs,
            }
        )
    return out


def build_deploy_manifest(
    *,
    target: DeployTarget,
    project_id: str,
    files: list[dict[str, Any]],
) -> dict[str, Any]:
    """Generate a deterministic, verifiable dry-run deploy bundle manifest from workspace files."""
    label, keys, docs = _target_env(target)
    missing = [k for k in keys if not (os.getenv(k) or "").strip()]
    digest = hashlib.sha256()
    file_summary: list[dict[str, Any]] = []
    for f in sorted(files, key=lambda x: str(x.get("path") or "")):
        p = str(f.get("path") or "")
        sz = int(f.get("size_bytes") or 0)
        digest.update(f"{p}:{sz}\n".encode("utf-8"))
        file_summary.append({"path": p, "sizeBytes": sz})

    if target == "cloudflare-pages":
        steps = [
            "Run `npm run build` to produce `dist/`.",
            f"Upload `dist/` to Cloudflare Pages project `{project_id}` via Wrangler or Direct Upload API.",
            "Set environment variables (`CORS_ORIGINS`, `VITE_API_BASE_URL`) in Cloudflare Dashboard.",
        ]
    elif target == "vercel":
        steps = [
            "Push repository or upload project files via Vercel Deployments REST API.",
            "Configure build command `npm run build` and output directory `dist`.",
            "Configure backend URL and secrets inside Vercel Project Settings.",
        ]
    else:
        steps = [
            f"Create branch `hina/{project_id}` with {len(file_summary)} scaffolded workspace files.",
            "Run CI checks (`pytest`, `tsc --noEmit`, `vite build`, `gitleaks`).",
            "Open pull request ready for review & staging deploy.",
        ]

    return {
        "mode": "dry_run",
        "liveDeployExecuted": False,
        "target": target,
        "targetName": label,
        "projectId": project_id,
        "bundleSha256": digest.hexdigest()[:16],
        "fileCount": len(file_summary),
        "files": file_summary[:60],
        "configured": len(missing) == 0,
        "missingEnv": missing,
        "requiredEnv": keys,
        "docsUrl": docs,
        "steps": steps,
    }
