"""Frozen v2 memory eval; scores real API writes/recall, not model reasoning.

No answer-aware extraction mock is installed. The selected offline mock has no
semantic extraction capability; that limitation stays visible in end-to-end scores.
A separate approved-fact track isolates retrieval among fixed distractors.
"""
from __future__ import annotations
import argparse, hashlib, json, os, sys, tempfile, time, unicodedata
from pathlib import Path
from uuid import uuid4

FIXTURE = Path(__file__).resolve().parents[1] / "tests/evals/memory_v2.json"
DISTRACTORS = [
 "The repository uses continuous integration for releases.",
 "The current project has a weekly backup schedule.",
 "The garden contains lavender and rosemary.",
 "The document template uses numbered headings.",
 "A bicycle is stored near the entrance.",
 "The camera supports manual exposure.",
 "The playlist contains instrumental jazz.",
 "The deployment checks use a staging environment.",
 "The shopping list contains rice and lentils.",
 "The reminder is about renewing a library book.",
 "The notebook has a green cover.",
 "The houseplant should be watered on Saturdays.",
]

def contains(content, aliases):
    clean = unicodedata.normalize("NFKC", content).casefold()
    return any(unicodedata.normalize("NFKC", a).casefold() in clean for a in aliases)

def evaluate(client, case):
    subject = "p1h-v2-" + uuid4().hex
    headers = {"X-HINAA-Dev-User": subject}
    memory = client.app.state.memory_service
    user = memory.ensure_user(subject).id
    def listed():
        response = client.get("/v1/privacy/memories", headers=headers)
        assert response.status_code == 200, response.text
        return response.json()["memories"]
    def settle():
        if hasattr(memory, "wait_for_idle"):
            assert memory.wait_for_idle(timeout=20), "background extraction did not finish"
    def turn(text, conversation):
        response = client.post("/v1/conversations/turns:stream", headers=headers, json={
            "sessionId": subject + "-" + conversation, "text": text,
            "providerMode": "mock", "responseMode": "conversation",
            "clientRequestId": uuid4().hex,
        })
        assert response.status_code == 200, response.text
        events = [json.loads(line) for line in response.text.splitlines() if line]
        assert not [event for event in events if event["type"] == "error"], events
        settle()
    turn(case["text"], "first")
    original_aliases = case.get("oldAliases", case["aliases"])
    initial = [row for row in listed() if contains(row["content"], original_aliases)]
    initial_saved = bool(initial)
    if case["kind"] == "contradiction":
        turn(case["replacement"], "update")
    if case["kind"] == "deletion" and initial:
        for row in initial:
            assert client.delete("/v1/privacy/memories/" + row["id"], headers=headers).status_code == 200
        turn(case["again"], "reprocess")
    # Fresh conversation prevents the first conversation's working history from answering.
    turn(case["query"], "second")
    active = listed()
    found = [row for row in active if contains(row["content"], case["aliases"])]
    recall = memory.retrieve(user, case["query"], token_budget=1024, limit=1)
    top_ids = {row["id"] for row in recall["results"]}
    success = initial_saved and bool(found) and any(row["id"] in top_ids for row in found)
    if case["kind"] == "contradiction":
        success = success and not any(contains(row["content"], case["oldAliases"]) for row in active)
    if case["kind"] == "deletion":
        success = initial_saved and not found and not any(contains(b, case["aliases"]) for b in recall["blocks"])
    result = {"id": case["id"], "kind": case["kind"], "language": case["language"],
              "initialSaved": initial_saved, "passed": success}
    if case["kind"] == "recall":
        # Independent identity and explicit approved fact: retrieval-only, not extraction.
        reader = memory.ensure_user(subject + "-retrieval").id
        golden = memory.remember(reader, case["gold"], explicit=True)
        for text in DISTRACTORS:
            memory.remember(reader, text, explicit=True)
        ranked = memory.retrieve(reader, case["query"], token_budget=1024, limit=1)
        result["retrievalOnly"] = bool(ranked["results"] and ranked["results"][0]["id"] == golden["id"])
    return result

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--label", required=True)
    args = parser.parse_args()
    fixture = json.loads(FIXTURE.read_text(encoding="utf8"))
    with tempfile.TemporaryDirectory(prefix="hina-p1h-eval-", ignore_cleanup_errors=True) as directory:
        root = Path(directory)
        for key in list(os.environ):
            if "API_KEY" in key.upper() or "API_KEYS" in key.upper():
                os.environ[key] = ""
        os.environ.update(
            HINAA_PROVIDER_MODE="mock", HINAA_AUTH_MODE="dev",
            HINAA_PERSISTENCE_ENABLED="true", HINAA_APPROVAL_SIGNING_KEY="42"*32,
            HINAA_DATABASE_URL="sqlite+pysqlite:///"+str(root/"api.db"),
            HINAA_DATA_DIR=str(root/"data"), HINAA_IDENTITY_PATH=str(root/"identity.json"),
            HINAA_LOCAL_WORKSPACE_DIR=str(root/"workspace"), HINAA_VMC_PORT="0",
            HINAA_REMINDER_SCHEDULER_ENABLED="false", HINAA_NEWS_SCHEDULER_ENABLED="false",
            HINAA_AUTOPILOT_SCHEDULER_ENABLED="false",
            HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from fastapi.testclient import TestClient
        from hinaa_api.main import create_app
        from hinaa_api.config import Settings
        from hinaa_api.agency import get_agency_runtime
        from hinaa_api.intelligence.heartbeat import heartbeat_daemon
        get_agency_runtime().start = lambda: None
        heartbeat_daemon.start = lambda: None
        results = []
        started = time.perf_counter()
        with TestClient(create_app(Settings(_env_file=None))) as client:
            for case in fixture["cases"]:
                try:
                    results.append(evaluate(client, case))
                except Exception as error:
                    results.append({"id":case["id"],"kind":case["kind"],"passed":False,"error":str(error)[:1000]})
        report = {
          "label":args.label, "fixtureSha256":hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
          "mode":"offline-mock-chat-real-api-sql-no-answer-aware-extraction",
          "limitation":"Mock has no semantic extraction; no live model reasoning claim.",
          "cases":results,
          "endToEnd":{"passed":sum(bool(r["passed"]) for r in results),"total":len(results)},
          "retrievalOnly":{"passed":sum(bool(r.get("retrievalOnly")) for r in results),"total":20},
          "elapsedSeconds":round(time.perf_counter()-started,3)}
        output = Path(args.output); output.parent.mkdir(parents=True,exist_ok=True)
        output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
        print(json.dumps({k:v for k,v in report.items() if k!="cases"}))
if __name__ == "__main__":
    main()
