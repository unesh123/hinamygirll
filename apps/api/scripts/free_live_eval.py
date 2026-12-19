"""Free-model-only live-evaluation boundary. No paid/network fallback."""

from __future__ import annotations

import json
import logging
import os
import secrets
import time

FREE_MODEL = "qwen/qwen3.8-max:free"


def isolated_settings(env_file, root, *, memory=True):
    from hinaa_api.config import Settings

    source = Settings(_env_file=env_file)
    keys = source.active_xkiro_keys
    if not keys:
        raise ValueError("xKiro key is missing")
    key, base = keys[0], source.active_xkiro_base_url
    for name in list(os.environ):
        if "API_KEY" in name.upper() or "API_KEYS" in name.upper():
            os.environ.pop(name, None)
    os.environ.update(
        HINAA_AUTH_MODE="dev",
        HINAA_PROVIDER_MODE="mock",
        HINAA_PERSISTENCE_ENABLED="true",
        HINAA_APPROVAL_SIGNING_KEY=secrets.token_hex(32),
        HINAA_DATABASE_URL="sqlite+pysqlite:///" + (root / "eval.db").as_posix(),
        HINAA_LOCAL_WORKSPACE_DIR=str(root / "workspace"),
        HINAA_DATA_DIR=str(root / "data"),
        HINAA_IDENTITY_PATH=str(root / "identity.json"),
        HINAA_VMC_PORT="0",
        HINAA_AGENT_MODEL_CALL_COST_BOUND_USD="0.001",
        HINAA_AUTOPILOT_SCHEDULER_ENABLED="false",
        HINAA_REMINDER_SCHEDULER_ENABLED="false",
        HINAA_NEWS_SCHEDULER_ENABLED="false",
        HINAA_ENABLE_OFFENSIVE_TOOLS="false",
        HINAA_MEMORY_EMBEDDING_PROVIDER="local",
        HINAA_MEMORY_LLM_EXTRACTION_ENABLED=str(memory).lower(),
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
    )
    return Settings(
        _env_file=None,
        XKIRO_API_KEY=key,
        XKIRO_BASE_URL=base,
        XKIRO_MODEL=FREE_MODEL,
        XKIRO_ALLOWED_MODELS=FREE_MODEL,
    ), keys


class FreeOnly:
    def __init__(self, settings, keys, max_requests):
        from urllib.parse import urlsplit

        self.host = urlsplit(settings.active_xkiro_base_url).hostname
        self.keys, self.max_requests, self.requests = keys, max_requests, []

    def redact(self, value):
        value = str(value)
        for key in self.keys:
            value = value.replace(key, "[REDACTED]")
        return value[:1800]

    def __enter__(self):
        import httpx

        self.original = httpx.AsyncClient.send
        guard = self

        async def bounded(client, request, *args, **kwargs):
            if request.url.host != guard.host or not request.url.path.endswith("/chat/completions"):
                raise RuntimeError("Live eval refused an unrelated network request")
            payload = json.loads(request.content)
            if payload.get("model") != FREE_MODEL:
                raise RuntimeError("Live eval refused a model other than the approved FREE model")
            if len(guard.requests) >= guard.max_requests:
                raise RuntimeError("Live eval HTTP request budget exhausted")
            for field in ("max_tokens", "max_completion_tokens"):
                if field in payload:
                    payload[field] = min(int(payload[field]), 1024)
            data = json.dumps(payload).encode()
            headers = dict(request.headers)
            headers["content-length"] = str(len(data))
            request = httpx.Request(
                request.method,
                request.url,
                headers=headers,
                content=data,
                extensions=request.extensions,
            )
            entry = {"request": len(guard.requests) + 1, "model": FREE_MODEL}
            guard.requests.append(entry)
            started = time.perf_counter()
            try:
                response = await guard.original(client, request, *args, **kwargs)
                entry["status"] = response.status_code
                if response.status_code >= 400:
                    entry["diagnostic"] = guard.redact(
                        (await response.aread()).decode("utf8", "replace")
                    )
                elif "application/json" in response.headers.get("content-type", ""):
                    body = json.loads(await response.aread())
                    entry["usage"] = body.get("usage")
                    entry["reportedModel"] = body.get("model")
                return response
            except Exception as error:
                entry["error"] = guard.redact(type(error).__name__ + ": " + str(error))
                raise
            finally:
                entry["elapsedSeconds"] = round(time.perf_counter() - started, 3)

        httpx.AsyncClient.send = bounded
        return self

    def __exit__(self, *args):
        import httpx

        httpx.AsyncClient.send = self.original


def quiet_backgrounds():
    from hinaa_api.agency import get_agency_runtime
    from hinaa_api.intelligence.heartbeat import heartbeat_daemon

    get_agency_runtime().start = lambda: None
    heartbeat_daemon.start = lambda: None
    logging.disable(logging.CRITICAL)
