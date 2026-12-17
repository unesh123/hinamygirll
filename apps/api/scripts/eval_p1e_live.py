"""One explicitly capped Fast Chat task. No fallback, at most five HTTP model requests."""

from __future__ import annotations
import argparse, asyncio, json, logging, os, tempfile, time, secrets
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.ERROR)
    started = time.perf_counter()
    report = {
        "mode": "live-fast-chat",
        "taskCount": 1,
        "successCount": 0,
        "maxTasks": 5,
        "maxHttpRequests": 5,
        "maxOutputTokensPerRequest": 768,
        "actualCostUsd": None,
        "http": [],
    }
    with tempfile.TemporaryDirectory(
        prefix="hina-p1e-live-", ignore_cleanup_errors=True
    ) as directory:
        root = Path(directory)
        os.environ.update(
            HINAA_AUTH_MODE="dev",
            HINAA_APPROVAL_SIGNING_KEY=secrets.token_hex(32),
            HINAA_LOCAL_WORKSPACE_DIR=str(root),
            HINAA_DATA_DIR=str(root / "data"),
            HINAA_IDENTITY_PATH=str(root / "identity.json"),
            HINAA_DATABASE_URL="sqlite+pysqlite:///:memory:",
            HINAA_AGENT_MODEL_CALL_COST_BOUND_USD="0.02",
            HF_HUB_OFFLINE="1",
            TRANSFORMERS_OFFLINE="1",
        )
        from hinaa_api.config import Settings

        source = Settings(_env_file=args.env_file)
        selected = "minimax/minimax-m2.5-highspeed"
        if (
            selected not in source.xkiro_allowed_models
            and "deepseek/deepseek-v3.2" in source.xkiro_allowed_models
        ):
            selected = "deepseek/deepseek-v3.2"
        # Both Fast Chat IDs were explicitly approved by the owner in Phase 0.
        allowed = list(dict.fromkeys([*source.xkiro_allowed_models, selected]))
        settings = source.model_copy(
            update={
                "auth_mode": "dev",
                "database_url": "sqlite+pysqlite:///:memory:",
                "persistence_enabled": True,
                "local_workspace_dir": root,
                "vmc_port": 0,
                "provider_mode": "mock",
                "reminder_scheduler_enabled": False,
                "news_scheduler_enabled": False,
                "autopilot_scheduler_enabled": False,
                "xkiro_allowed_models_raw": ",".join(allowed),
            }
        )
        report.update(provider="xkiro", model=selected, configured=source.xkiro_configured)
        secret_values = source.active_xkiro_keys

        def redact(value):
            text = str(value)
            for secret in secret_values:
                text = text.replace(secret, "[REDACTED]")
            return text[:1800]

        import httpx
        from urllib.parse import urlparse

        host = urlparse(source.active_xkiro_base_url or "").hostname
        original = httpx.AsyncClient.send

        async def bounded_send(client, request, *send_args, **send_kwargs):
            if request.url.host != host:
                raise RuntimeError("Live evaluation refused unrelated network traffic.")
            if len(report["http"]) >= 5:
                raise RuntimeError("Live evaluation HTTP budget exhausted.")
            entry = {"request": len(report["http"]) + 1}
            report["http"].append(entry)
            try:
                payload = json.loads(request.content)
                for key in ("max_tokens", "max_completion_tokens"):
                    if key in payload:
                        payload[key] = min(int(payload[key]), 768)
                content = json.dumps(payload).encode()
                headers = dict(request.headers)
                headers["content-length"] = str(len(content))
                request = httpx.Request(
                    request.method,
                    request.url,
                    headers=headers,
                    content=content,
                    extensions=request.extensions,
                )
                response = await original(client, request, *send_args, **send_kwargs)
                entry["status"] = response.status_code
                if response.status_code >= 400:
                    entry["diagnostic"] = redact(
                        (await response.aread()).decode("utf8", errors="replace")
                    )
                return response
            except Exception as error:
                entry["error"] = redact(error)
                raise

        httpx.AsyncClient.send = bounded_send
        try:
            if not source.xkiro_configured:
                report.update(
                    status="not_configured",
                    diagnostic="No configured xKiro key/base URL found in the supplied backend env file.",
                )
            else:
                from fastapi.testclient import TestClient
                from hinaa_api.main import create_app

                (root / "source.txt").write_text(
                    "Project Sakura uses two checkpoints. The next release is Friday.",
                    encoding="utf8",
                )
                from hinaa_api.agency import get_agency_runtime
                from hinaa_api.intelligence.heartbeat import heartbeat_daemon

                get_agency_runtime().start = lambda: None
                heartbeat_daemon.start = lambda: None
                with TestClient(
                    create_app(settings),
                    base_url="http://127.0.0.1",
                    headers={"X-HINAA-Dev-User": "live-eval-owner"},
                ) as client:
                    response = client.post(
                        "/v1/conversations/turns:stream",
                        json={
                            "sessionId": "p1e-live",
                            "providerMode": "xkiro",
                            "brainModel": selected,
                            "responseMode": "automation",
                            "text": "/agent Use file_read to read source.txt, then use file_write to create report.txt containing a one-sentence summary of that file. Do not use web, paid media, terminal or external tools. After the write returns, finish.",
                            "agentBudget": {"maxSteps": 3, "maxWallMs": 60000, "maxCostUsd": 0.10},
                        },
                    )
                    if response.status_code != 200:
                        report.update(
                            status="http_error",
                            apiStatus=response.status_code,
                            diagnostic=redact(response.text),
                        )
                    else:
                        events = [
                            json.loads(line) for line in response.text.splitlines() if line.strip()
                        ]
                        run_id = next(
                            event["runId"] for event in events if event.get("type") == "run.started"
                        )
                        snapshot = client.get("/v1/runs/" + run_id).json()
                        report.update(
                            status=snapshot["status"],
                            runId=run_id,
                            steps=snapshot["stepsUsed"],
                            errors=[
                                event["event"]["payload"]
                                for event in events
                                if event.get("type") == "run.event"
                                and event["event"]["type"] == "error"
                            ],
                        )
                        output = root / "report.txt"
                        content = output.read_text(encoding="utf8") if output.exists() else ""
                        report["artifactVerified"] = bool(
                            content and "sakura" in content.lower() and "friday" in content.lower()
                        )
                        report["successCount"] = int(
                            snapshot["status"] == "succeeded" and report["artifactVerified"]
                        )
                        report["artifactText"] = content[:1000]
                        from hinaa_api.runs.models import RunHead

                        with client.app.state.run_store.factory() as session:
                            head = session.get(RunHead, run_id)
                            report["reservedCostUpperBoundUsd"] = head.cost_microusd / 1000000
        except Exception as error:
            report.update(status="evaluation_error", diagnostic=redact(error))
        finally:
            httpx.AsyncClient.send = original
    report["elapsedSeconds"] = round(time.perf_counter() - started, 3)
    report["costNote"] = (
        "Accounting reserves the configured per-call bound; actual provider billing was not reported. A financial guarantee requires a matching provider tariff."
    )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
