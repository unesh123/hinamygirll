"""Up to five real file-agent tasks, restricted to the approved FREE brain."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from free_live_eval import FREE_MODEL, FreeOnly, isolated_settings, quiet_backgrounds

TASKS = [
    {
        "id": "summary",
        "files": {"source.txt": "Project Sakura uses two checkpoints. The next release is Friday."},
        "prompt": "Use file_read to read source.txt, then file_write to create report.txt containing a one-sentence summary.",
        "output": "report.txt",
        "expected": ["sakura", "friday"],
    },
    {
        "id": "todo",
        "files": {"notes.txt": "Meeting: deploy on Friday; update the handbook before deployment."},
        "prompt": "Use file_read to read notes.txt, then file_write to create todo.txt containing the two action items.",
        "output": "todo.txt",
        "expected": ["deploy", "handbook"],
    },
    {
        "id": "arithmetic",
        "files": {"budget.json": '{"camera":12,"audio":8,"lighting":5}'},
        "prompt": "Use file_read to read budget.json, add its three amounts, then file_write to create total.txt containing the total as a number.",
        "output": "total.txt",
        "expected": ["25"],
    },
    {
        "id": "inventory",
        "files": {"alpha.txt": "alpha", "beta.txt": "beta"},
        "prompt": "Use workspace_list_files to list this workspace, then file_write to create inventory.txt listing the existing .txt filenames.",
        "output": "inventory.txt",
        "expected": ["alpha.txt", "beta.txt"],
    },
    {
        "id": "combine",
        "files": {
            "red.txt": "The RED checkpoint verifies audio.",
            "blue.txt": "The BLUE checkpoint verifies captions.",
        },
        "prompt": "Use file_read to read red.txt and blue.txt, then file_write to create combined.txt summarising both checkpoints.",
        "output": "combined.txt",
        "expected": ["red", "blue", "audio", "captions"],
    },
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--tasks", type=int, choices=range(1, 6), default=5)
    parser.add_argument("--model", choices=[FREE_MODEL], default=FREE_MODEL)
    args = parser.parse_args()
    results = []
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(
        prefix="hina-p1e-free-live-", ignore_cleanup_errors=True
    ) as directory:
        root = Path(directory)
        settings, keys = isolated_settings(args.env_file, root, memory=False)
        from fastapi.testclient import TestClient

        from hinaa_api.main import create_app
        from hinaa_api.tools import policy

        quiet_backgrounds()
        original = policy.decide

        def scoped(name, *a, **kw):
            if name not in {"file_read", "file_write", "workspace_list_files"}:
                return policy.Verdict(
                    False, "EVAL_TOOL_OUT_OF_SCOPE", "Live eval only permits scoped file tools."
                )
            return original(name, *a, **kw)

        policy.decide = scoped
        try:
            with FreeOnly(settings, keys, args.tasks * 5) as guard:
                for index, task in enumerate(TASKS[: args.tasks], 1):
                    folder = settings.local_workspace_dir / str(index)
                    folder.mkdir(parents=True, exist_ok=True)
                    for name, text in task["files"].items():
                        (folder / name).write_text(text, encoding="utf8")
                    scoped_settings = settings.model_copy(update={"local_workspace_dir": folder})
                    result = {"id": task["id"], "passed": False}
                    before = len(guard.requests)
                    # Per-task HTTP cap includes retries. No memory model calls.
                    guard.max_requests = before + 5
                    try:
                        with TestClient(
                            create_app(scoped_settings),
                            base_url="http://127.0.0.1",
                            headers={"X-HINAA-Dev-User": "free-agent-eval-" + str(index)},
                        ) as client:
                            response = client.post(
                                "/v1/conversations/turns:stream",
                                json={
                                    "sessionId": "p2a-live-" + task["id"],
                                    "providerMode": "xkiro",
                                    "brainModel": FREE_MODEL,
                                    "responseMode": "automation",
                                    "text": "/agent "
                                    + task["prompt"]
                                    + " Only use the named file tools; no web, terminal, paid or external tools. After successful write, finish with no more tools.",
                                    "agentBudget": {
                                        "maxSteps": 4,
                                        "maxWallMs": 90000,
                                        "maxCostUsd": 0.1,
                                    },
                                },
                            )
                            if response.status_code != 200:
                                result.update(
                                    status="http_error",
                                    apiStatus=response.status_code,
                                    diagnostic=guard.redact(response.text),
                                )
                            else:
                                events = [
                                    json.loads(line)
                                    for line in response.text.splitlines()
                                    if line.strip()
                                ]
                                run_id = next(
                                    (
                                        event["runId"]
                                        for event in events
                                        if event.get("type") == "run.started"
                                    ),
                                    None,
                                )
                                if run_id:
                                    state = client.get("/v1/runs/" + run_id).json()
                                    result.update(
                                        status=state.get("status"),
                                        steps=state.get("stepsUsed"),
                                        runId=run_id,
                                    )
                                output = folder / task["output"]
                                content = (
                                    output.read_text(encoding="utf8") if output.is_file() else ""
                                )
                                result["artifactVerified"] = bool(
                                    content
                                    and all(term in content.casefold() for term in task["expected"])
                                )
                                result["passed"] = (
                                    result.get("status") == "succeeded"
                                    and result["artifactVerified"]
                                )
                                result["errors"] = [
                                    event.get("event", {}).get("payload")
                                    for event in events
                                    if event.get("type") == "run.event"
                                    and event.get("event", {}).get("type") == "error"
                                ]
                                result["artifactText"] = content[:1000]
                    except Exception as error:
                        result.update(
                            status="evaluation_error",
                            diagnostic=guard.redact(type(error).__name__ + ": " + str(error)),
                        )
                    result["httpRequests"] = len(guard.requests) - before
                    results.append(result)
                    print(json.dumps({"task": index, **result}, ensure_ascii=False), flush=True)
                    if any(r.get("status") in (401, 402, 403) for r in guard.requests):
                        break
        finally:
            policy.decide = original
        report = {
            "provider": "xkiro",
            "model": FREE_MODEL,
            "taskCount": len(results),
            "maxTasks": args.tasks,
            "successCount": sum(r["passed"] for r in results),
            "maxHttpRequests": args.tasks * 5,
            "http": guard.requests,
            "tasks": results,
            "elapsedSeconds": round(time.perf_counter() - started, 3),
            "actualCostUsd": None,
            "billing": "Only the owner-approved FREE model was permitted; provider billing was not independently verified.",
            "scope": "Actual Hina agent loop and real workspace file operations. No scripted artifact output or answer-aware provider mocks.",
        }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("http", "tasks")}), flush=True)


if __name__ == "__main__":
    main()
