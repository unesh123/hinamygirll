"""Run the frozen 30-case v2 through the real FREE brain; no answer-aware mock."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eval_p1h_memory import FIXTURE, evaluate
from free_live_eval import FREE_MODEL, FreeOnly, isolated_settings, quiet_backgrounds


class LiveClient:
    def __init__(self, client):
        self.client, self.app = client, client.app

    def post(self, path, **kwargs):
        if "turns:stream" in path:
            kwargs["json"] = {**kwargs["json"], "providerMode": "xkiro", "brainModel": FREE_MODEL}
        return self.client.post(path, **kwargs)

    def get(self, *args, **kwargs):
        return self.client.get(*args, **kwargs)

    def delete(self, *args, **kwargs):
        return self.client.delete(*args, **kwargs)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    cases = json.loads(FIXTURE.read_text(encoding="utf8"))["cases"]
    results = []
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(
        prefix="hina-p2a-live-memory-", ignore_cleanup_errors=True
    ) as directory:
        settings, keys = isolated_settings(args.env_file, Path(directory))
        from fastapi.testclient import TestClient

        from hinaa_api.main import create_app

        quiet_backgrounds()
        with FreeOnly(settings, keys, 220) as guard, TestClient(create_app(settings)) as client:
            for index, case in enumerate(cases, 1):
                try:
                    result = evaluate(LiveClient(client), case)
                except Exception as error:
                    result = {
                        "id": case["id"],
                        "kind": case["kind"],
                        "passed": False,
                        "error": guard.redact(type(error).__name__ + ": " + str(error)),
                    }
                results.append(result)
                print(
                    json.dumps(
                        {
                            "case": index,
                            "id": case["id"],
                            "passed": result["passed"],
                            "httpRequests": len(guard.requests),
                        }
                    ),
                    flush=True,
                )
                if any(r.get("status") in (401, 402, 403) for r in guard.requests):
                    break
        report = {
            "provider": "xkiro",
            "model": FREE_MODEL,
            "fixtureSha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
            "baselineOffline": {"passed": 8, "total": 30},
            "endToEnd": {
                "passed": sum(r["passed"] for r in results),
                "total": 30,
                "attempted": len(results),
            },
            "retrievalOnly": {
                "passed": sum(bool(r.get("retrievalOnly")) for r in results),
                "total": 20,
            },
            "cases": results,
            "http": guard.requests,
            "maxHttpRequests": 220,
            "elapsedSeconds": round(time.perf_counter() - started, 3),
            "limitations": "Same frozen memory integration/retrieval assertions; this is not a general intelligence benchmark. API integration uses real selected-model replies and extraction; the score does not grade the prose of the final reply.",
            "billing": "Only the owner-approved :free model was allowed. Actual monetary billing was not reported.",
        }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("cases", "http")}), flush=True)


if __name__ == "__main__":
    main()
