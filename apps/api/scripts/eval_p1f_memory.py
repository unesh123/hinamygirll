"""Offline memory wiring evals: scripted provider, real API, SQL, prompts and ownership."""

from __future__ import annotations
import json
from uuid import uuid4

FACTS = [
    ("name", "My name is Amethyst.", "Amethyst"),
    ("location", "I live in Willowford.", "Willowford"),
    ("work", "I work as a botanist.", "botanist"),
    ("study", "I study astrophysics.", "astrophysics"),
    ("color", "My favorite color is cerulean.", "cerulean"),
    ("timezone", "My timezone is Asia/Kathmandu.", "Asia/Kathmandu"),
    ("like", "I like pottery.", "pottery"),
    ("dislike", "I dislike fennel.", "fennel"),
    ("language", "Please reply in Nepali.", "Nepali"),
    ("pet", "Remember that my cat is called Kumo.", "Kumo"),
]
REPLACEMENTS = [
    ("name", "My name is Citrine.", "Citrine"),
    ("location", "I live in Brookmere.", "Brookmere"),
    ("work", "I work as a cartographer.", "cartographer"),
    ("study", "I study ornithology.", "ornithology"),
    ("color", "My favorite color is vermilion.", "vermilion"),
]
CASES = [
    {"id": "recall-" + name, "kind": "recall", "fact": text, "value": value}
    for name, text, value in FACTS
]
CASES += [
    {
        "id": "update-" + new[0],
        "kind": "update",
        "fact": old[1],
        "value": old[2],
        "replacement": new[1],
        "newValue": new[2],
    }
    for old, new in zip(FACTS[:5], REPLACEMENTS)
]
CASES += [
    {"id": "delete-" + name, "kind": "delete", "fact": text, "value": value}
    for name, text, value in FACTS[:5]
]


def make_echo_model():
    from hinaa_api.providers.mock import MockLLMProvider
    from hinaa_api.providers.base import ProviderResult
    from hinaa_api.prompts import build_plan_from_text

    class Model(MockLLMProvider):
        def __init__(self):
            self.prompts = []

        async def create_plan(self, text, companion_id, language, history, prompt=None):
            assembled = repr(prompt)
            self.prompts.append(assembled)
            # Echo only bytes actually supplied by the memory integration.
            tokens = [value for _, _, value in FACTS] + [value for _, _, value in REPLACEMENTS]
            seen = [value for value in tokens if value in assembled]
            plan = build_plan_from_text(
                text="Context evidence: " + ", ".join(seen),
                companion_id=companion_id,
                language=language,
                depth="conversational",
            )
            return ProviderResult(plan, self.id, 1)

    return Model()


def evaluate_case(client, case):
    owner = "p1f-" + uuid4().hex
    headers = {"X-HINAA-Dev-User": owner}
    model = make_echo_model()
    previous = client.app.state.service.router.mock_llm
    client.app.state.service.router.mock_llm = model

    def turn(text, conversation):
        response = client.post(
            "/v1/conversations/turns:stream",
            headers=headers,
            json={
                "sessionId": conversation,
                "text": text,
                "providerMode": "mock",
                "clientRequestId": uuid4().hex,
                "responseMode": "conversation",
            },
        )
        assert response.status_code == 200, response.text
        events = [json.loads(line) for line in response.text.splitlines() if line]
        assert not [event for event in events if event["type"] == "error"], events
        return events

    try:
        turn(case["fact"], owner + "-first")
        listed = client.get("/v1/privacy/memories", headers=headers).json()["memories"]
        assert any(case["value"] in row["content"] for row in listed), listed
        if case["kind"] == "update":
            turn(case["replacement"], owner + "-update")
        elif case["kind"] == "delete":
            for row in listed:
                if case["value"] in row["content"]:
                    response = client.delete("/v1/privacy/memories/" + row["id"], headers=headers)
                    assert response.status_code == 200
            # Reprocessing the old source must not silently resurrect a deleted fact.
            turn(case["fact"], owner + "-old-source-again")
        events = turn("Tell me the profile facts you remember about me.", owner + "-second")
        prompt = model.prompts[-1]
        if case["kind"] == "delete":
            assert case["value"] not in prompt, prompt
            assert not any(
                case["value"] in row["content"]
                for row in client.get("/v1/privacy/memories", headers=headers).json()["memories"]
            )
        else:
            expected = case.get("newValue", case["value"])
            assert expected in prompt, prompt
            if case["kind"] == "update":
                assert case["value"] not in prompt, prompt
            final = next(event["plan"] for event in events if event["type"] == "plan")
            assert expected in final["displayText"]
        return {"id": case["id"], "kind": case["kind"], "passed": True}
    finally:
        client.app.state.service.router.mock_llm = previous


def main():
    import argparse, os, sys, tempfile, time
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(
        prefix="hina-p1f-evals-", ignore_cleanup_errors=True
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
        from hinaa_api.main import create_app
        from hinaa_api.config import Settings
        from fastapi.testclient import TestClient
        from hinaa_api.agency import get_agency_runtime
        from hinaa_api.intelligence.heartbeat import heartbeat_daemon

        get_agency_runtime().start = lambda: None
        heartbeat_daemon.start = lambda: None
        results = []
        with TestClient(create_app(Settings(_env_file=None))) as client:
            for case in CASES:
                try:
                    results.append(evaluate_case(client, case))
                except Exception as error:
                    results.append(
                        {
                            "id": case["id"],
                            "kind": case["kind"],
                            "passed": False,
                            "error": str(error)[:2000],
                        }
                    )
        report = {
            "mode": "offline-scripted-provider-real-api-sql-prompts",
            "cases": results,
            "counts": {
                kind: {
                    "passed": sum(row["passed"] for row in results if row["kind"] == kind),
                    "total": sum(row["kind"] == kind for row in results),
                }
                for kind in ("recall", "update", "delete")
            },
            "elapsedSeconds": round(time.perf_counter() - started, 3),
        }
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2), encoding="utf8")
        print(json.dumps(report["counts"]))
        if not all(row["passed"] for row in results):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
