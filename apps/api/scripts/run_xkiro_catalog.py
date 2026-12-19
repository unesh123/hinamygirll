"""Opt-in local API launcher using the owner's authenticated xKiro catalog.

Only GET /models is used during discovery. The env file is never rewritten.
Normal application startup retains its configured allowlist.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hinaa_api.config import Settings


def catalog_settings(settings: Settings, client: httpx.Client) -> tuple[Settings, dict]:
    key = settings.active_xkiro_key
    if key is None or not key.get_secret_value().strip():
        raise ValueError("xKiro key is missing; no settings changed")
    base = settings.active_xkiro_base_url.rstrip("/")
    if not base.endswith("/v1"):
        base += "/v1"
    response = client.get(
        base + "/models",
        headers={"Authorization": "Bearer " + key.get_secret_value()},
        timeout=20,
        follow_redirects=False,
    )
    if response.status_code != 200:
        # Do not expose upstream bodies: they may reflect credentials.
        raise ValueError(f"xKiro catalog returned HTTP {response.status_code}; no settings changed")
    payload = response.json()
    entries = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        raise ValueError("xKiro catalog has no model list; no settings changed")
    available: list[str] = []
    unavailable: list[dict] = []
    for row in entries:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            continue
        model = row["id"].strip()
        if not model or model == "*" or row.get("modality", "chat") != "chat":
            continue
        access = row.get("access")
        if isinstance(access, dict) and access.get("available") is True:
            if model not in available:
                available.append(model)
        else:
            unavailable.append(
                {
                    "id": model,
                    "reason": access.get("reason")
                    if isinstance(access, dict)
                    else "access_not_confirmed",
                }
            )
    if not available:
        raise ValueError("xKiro returned no confirmed available chat models; no settings changed")
    default = settings.active_xkiro_model
    if default not in available:
        raise ValueError(
            f"Configured xKiro model {default!r} is not available; choose an available default explicitly"
        )
    configured = settings.model_copy(
        update={
            "provider_mode": "xkiro",
            "xkiro_model": default,
            "xkiro_allowed_models_raw": ",".join(available),
        }
    )
    return configured, {
        "catalogHttp": 200,
        "listed": len(entries),
        "available": len(available),
        "defaultModel": default,
        "unavailable": unavailable,
        "generationRequestsForVerification": 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument(
        "--catalog-only",
        action="store_true",
        help="Check metadata and exit without starting the API",
    )
    parser.add_argument(
        "--web-origin", help="Allow this local frontend origin in addition to configured origins"
    )
    parser.add_argument("--port", type=int, default=8199)
    args = parser.parse_args()
    settings = Settings(_env_file=args.env_file)
    with httpx.Client() as client:
        settings, summary = catalog_settings(settings, client)
    if args.web_origin:
        settings = settings.model_copy(
            update={"cors_origins": list(dict.fromkeys([*settings.cors_origins, args.web_origin]))}
        )
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    if not args.catalog_only:
        from hinaa_api.main import create_app
        import uvicorn

        uvicorn.run(create_app(settings), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
