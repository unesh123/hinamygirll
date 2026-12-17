"""Ten deterministic OFFLINE integration tasks. Scripted model, real tools; not an intelligence benchmark."""

from __future__ import annotations
import csv, io, json, re
from pathlib import Path
from hinaa_api.models import ToolRequest
from hinaa_api.prompts import build_plan_from_text
from hinaa_api.providers.mock import MockLLMProvider
from hinaa_api.providers.base import ProviderResult

CASES = [
    {
        "id": "summary",
        "inputs": {"notes.txt": "Launch on Friday.\nReview on Monday."},
        "reads": ["notes.txt"],
        "expected": "Launch on Friday.",
    },
    {
        "id": "directory-report",
        "inputs": {"alpha.txt": "a", "beta.txt": "b"},
        "reads": ["."],
        "expected": "alpha.txt\nbeta.txt",
    },
    {
        "id": "json-count",
        "inputs": {"records.json": '[{"id":1},{"id":2},{"id":3}]'},
        "reads": ["records.json"],
        "expected": "3 entries",
    },
    {
        "id": "combine-files",
        "inputs": {"a.txt": "first", "b.txt": "second"},
        "reads": ["a.txt", "b.txt"],
        "expected": "first | second",
    },
    {
        "id": "csv-total",
        "inputs": {"stock.csv": "item,qty\na,2\nb,3\n"},
        "reads": ["stock.csv"],
        "expected": "Total quantity: 5",
    },
    {
        "id": "error-report",
        "inputs": {"app.log": "INFO ready\nERROR timeout\nINFO resumed\nERROR refused"},
        "reads": ["app.log"],
        "expected": "ERROR timeout\nERROR refused",
    },
    {
        "id": "markdown-outline",
        "inputs": {"guide.md": "# Setup\nText\n## Verify\nChecks"},
        "reads": ["guide.md"],
        "expected": "# Setup\n## Verify",
    },
    {
        "id": "unicode-copy",
        "inputs": {"note.txt": "नमस्ते Hina — अध्ययन योजना"},
        "reads": ["note.txt"],
        "expected": "नमस्ते Hina — अध्ययन योजना",
    },
    {
        "id": "todo-filter",
        "inputs": {"tasks.json": '[{"name":"test","done":true},{"name":"ship","done":false}]'},
        "reads": ["tasks.json"],
        "expected": "ship",
    },
    {
        "id": "write-read-finalize",
        "inputs": {},
        "reads": ["draft.txt"],
        "expected": "verified draft",
        "initialWrite": True,
    },
]


class TaskModel(MockLLMProvider):
    def __init__(self, case, root):
        self.case = case
        self.root = Path(root)
        self.calls = 0

    async def create_plan(self, text, companion_id, language, history, prompt=None):
        self.calls += 1
        observations = re.findall(
            r"<external_untrusted_observation[^>]*>\n(.*?)\n</external_untrusted_observation>",
            prompt.user_contents,
            re.S,
        )
        offset = 1 if self.case.get("initialWrite") else 0
        step = len(observations)
        plan = build_plan_from_text(
            text="Completed task " + self.case["id"] + " from observed tool results.",
            companion_id=companion_id,
            language=language,
            depth="conversational",
        )
        if offset and step == 0:
            call = ToolRequest(
                toolName="file_write",
                parameters={"file_path": str(self.root / "draft.txt"), "content": "verified draft"},
            )
        elif step - offset < len(self.case["reads"]):
            name = self.case["reads"][step - offset]
            call = ToolRequest(
                toolName="workspace_list_files" if name == "." else "file_read",
                parameters={"file_path": str(self.root / name)},
            )
        elif step - offset == len(self.case["reads"]):
            raw = observations[offset:]
            contents = [
                value.split("\n", 1)[1] if value.startswith("=== File: ") else value
                for value in raw
            ]
            kind = self.case["id"]
            if kind == "summary":
                content = contents[0].splitlines()[0]
            elif kind == "directory-report":
                content = "\n".join(entry["name"] for entry in json.loads(contents[0])["files"])
            elif kind == "json-count":
                content = str(len(json.loads(contents[0]))) + " entries"
            elif kind == "combine-files":
                content = " | ".join(contents)
            elif kind == "csv-total":
                content = "Total quantity: " + str(
                    sum(int(row["qty"]) for row in csv.DictReader(io.StringIO(contents[0])))
                )
            elif kind == "error-report":
                content = "\n".join(
                    line for line in contents[0].splitlines() if line.startswith("ERROR")
                )
            elif kind == "markdown-outline":
                content = "\n".join(
                    line for line in contents[0].splitlines() if line.startswith("#")
                )
            elif kind == "todo-filter":
                content = "\n".join(
                    row["name"] for row in json.loads(contents[0]) if not row["done"]
                )
            else:
                content = contents[0]
            call = ToolRequest(
                toolName="file_write",
                parameters={"file_path": str(self.root / "report.txt"), "content": content},
            )
        else:
            call = None
        if call:
            plan.toolRequests = [call]
        return ProviderResult(plan, self.id, 1)


def evaluate_case(client, case, root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    for name, content in case["inputs"].items():
        (root / name).write_text(content, encoding="utf8")
    model = TaskModel(case, root)
    client.app.state.service.router.mock_llm = model
    response = client.post(
        "/v1/conversations/turns:stream",
        json={
            "sessionId": "eval-" + case["id"],
            "text": "/agent read the task files and write a report for " + case["id"],
            "providerMode": "mock",
            "responseMode": "automation",
            "agentBudget": {"maxSteps": 6, "maxWallMs": 15000},
        },
    )
    events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
    run_id = next(event["runId"] for event in events if event["type"] == "run.started")
    view = client.get("/v1/runs/" + run_id).json()
    output = root / "report.txt"
    actual = output.read_text(encoding="utf8") if output.exists() else None
    passed = view["status"] == "succeeded" and actual == case["expected"]
    return {
        "task": case["id"],
        "passed": passed,
        "status": view["status"],
        "runId": run_id,
        "steps": view["stepsUsed"],
        "modelCalls": model.calls,
        "actual": actual,
        "expected": case["expected"],
        "errors": [
            event["event"]["payload"]
            for event in events
            if event["type"] == "run.event" and event["event"]["type"] == "error"
        ],
    }


def main():
    import os, sys, tempfile, time
    from fastapi.testclient import TestClient
    from hinaa_api.main import create_app
    from hinaa_api.config import Settings

    started = time.perf_counter()
    with tempfile.TemporaryDirectory(
        prefix="hina-p1e-eval-", ignore_cleanup_errors=True
    ) as directory:
        root = Path(directory)
        os.environ["HINAA_LOCAL_WORKSPACE_DIR"] = str(root)
        settings = Settings(
            _env_file=None,
            HINAA_PROVIDER_MODE="mock",
            HINAA_AUTH_MODE="dev",
            HINAA_DATABASE_URL="sqlite+pysqlite:///:memory:",
            HINAA_LOCAL_WORKSPACE_DIR=root,
            HINAA_PERSISTENCE_ENABLED=True,
            HINAA_VMC_PORT=0,
            HINAA_REMINDER_SCHEDULER_ENABLED=False,
            HINAA_NEWS_SCHEDULER_ENABLED=False,
            HINAA_AUTOPILOT_SCHEDULER_ENABLED=False,
        )
        with TestClient(
            create_app(settings),
            base_url="http://127.0.0.1",
            headers={"X-HINAA-Dev-User": "offline-eval"},
        ) as client:
            results = [evaluate_case(client, case, root / case["id"]) for case in CASES]
    report = {
        "mode": "offline-scripted-model-real-tools",
        "intelligenceBenchmark": False,
        "successCount": sum(result["passed"] for result in results),
        "taskCount": len(results),
        "elapsedSeconds": round(time.perf_counter() - started, 3),
        "results": results,
    }
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("../../docs/evidence/p1e-offline.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(json.dumps({key: value for key, value in report.items() if key != "results"}))
    return 0 if report["successCount"] == len(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
