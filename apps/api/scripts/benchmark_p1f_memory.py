"""Real-loopback mock-provider TTFT, excluding local greeting shortcuts."""

from __future__ import annotations
import argparse, json, os, socket, statistics, sys, tempfile, threading, time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True)
    parser.add_argument("--api-root", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--output", required=True)
    parser.add_argument("--samples", type=int, default=60)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(
        prefix="hina-memory-bench-", ignore_cleanup_errors=True
    ) as directory:
        root = Path(directory)
        for key in list(os.environ):
            if "API_KEY" in key.upper() or "API_KEYS" in key.upper():
                os.environ[key] = ""
        os.environ.update(
            HINAA_PROVIDER_MODE="mock",
            HINAA_AUTH_MODE="dev",
            HINAA_PERSISTENCE_ENABLED="true",
            HINAA_APPROVAL_SIGNING_KEY="42" * 32,
            HINAA_DATABASE_URL="sqlite+pysqlite:///" + str(root / "api.db"),
            HINAA_DATA_DIR=str(root / "data"),
            HINAA_IDENTITY_PATH=str(root / "identity.json"),
            HINAA_LOCAL_WORKSPACE_DIR=str(root / "workspace"),
            HINAA_VMC_PORT="0",
            HINAA_REMINDER_SCHEDULER_ENABLED="false",
            HINAA_NEWS_SCHEDULER_ENABLED="false",
            HINAA_AUTOPILOT_SCHEDULER_ENABLED="false",
            HF_HUB_OFFLINE="1",
            TRANSFORMERS_OFFLINE="1",
        )
        sys.path.insert(0, str(Path(args.api_root).resolve()))
        import httpx, uvicorn
        from hinaa_api.config import Settings
        from hinaa_api.main import create_app
        from hinaa_api.providers.mock import MockLLMProvider
        from hinaa_api.agency import get_agency_runtime
        from hinaa_api.intelligence.heartbeat import heartbeat_daemon

        get_agency_runtime().start = lambda: None
        heartbeat_daemon.start = lambda: None

        class Model(MockLLMProvider):
            calls = 0

            async def create_plan(self, *params, **kwargs):
                self.calls += 1
                return await super().create_plan(*params, **kwargs)

        app = create_app(Settings(_env_file=None))
        model = Model()
        app.state.service.router.mock_llm = model
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        deadline = time.monotonic() + 40
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert server.started
        timings = []
        sql_counts = []
        from sqlalchemy import event
        from sqlalchemy.engine import Engine
        counter = [0]
        def count_query(*unused):
            counter[0] += 1
        event.listen(Engine, "before_cursor_execute", count_query)
        try:
            with httpx.Client(
                base_url="http://127.0.0.1:" + str(port),
                headers={"X-HINAA-Dev-User": "memory-benchmark-owner"},
                timeout=30,
                trust_env=False,
            ) as client:
                for i in range(args.samples + 10):
                    start = time.perf_counter()
                    initial_queries = counter[0]
                    first = None
                    with client.stream(
                        "POST",
                        "/v1/conversations/turns:stream",
                        json={
                            "sessionId": "casual-" + str(i),
                            "text": "How is your afternoon going today?",
                            "providerMode": "mock",
                            "responseMode": "conversation",
                        },
                    ) as response:
                        assert response.status_code == 200
                        for line in response.iter_lines():
                            if not line:
                                continue
                            event = json.loads(line)
                            assert event["type"] != "error", event
                            if (
                                event["type"] == "text.delta"
                                and event.get("delta")
                                and first is None
                            ):
                                first = (time.perf_counter() - start) * 1000
                    assert first is not None
                    if i >= 10:
                        timings.append(first)
                        sql_counts.append(counter[0] - initial_queries)
            assert model.calls == args.samples + 10, model.calls
        finally:
            server.should_exit = True
            thread.join(15)
        values = sorted(timings)
        report = {
            "label": args.label,
            "apiRoot": str(Path(args.api_root).resolve()),
            "sqlQueriesPerTurnMedian": statistics.median(sql_counts),
            "provider": "mock",
            "transport": "real loopback HTTP",
            "samples": len(values),
            "warmups": 10,
            "modelCalls": model.calls,
            "p50Ms": round(statistics.median(values), 3),
            "p95Ms": round(values[max(0, int(len(values) * 0.95) - 1)], 3),
            "rawMs": [round(x, 3) for x in timings],
        }
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2), encoding="utf8")
        print(json.dumps({k: v for k, v in report.items() if k != "rawMs"}))


if __name__ == "__main__":
    main()
