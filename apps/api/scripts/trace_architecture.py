"""Opt-in offline API architecture evidence. Never imported by the app."""
from __future__ import annotations

import argparse
import csv
from collections import Counter
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
from uuid import uuid4

API_ROOT = Path(__file__).resolve().parents[1]
REPO = API_ROOT.parents[1]
SOURCE = API_ROOT / "hinaa_api"


class CallTrace:
    """Count first frame entries, not coroutine resume events or recycled IDs."""

    def __init__(self):
        self.seen = set()
        self.counts = Counter()
        self.edges = Counter()

    def profile(self, frame, event, arg):
        if event != "call" or frame in self.seen:
            return
        module = frame.f_globals.get("__name__", "")
        if not module.startswith("hinaa_api"):
            return
        self.seen.add(frame)  # Retain frames until stop to prevent ID reuse.
        obj = frame.f_locals.get("self", frame.f_locals.get("cls"))
        cls = obj if isinstance(obj, type) else type(obj)
        class_name = cls.__qualname__ if cls.__module__.startswith("hinaa_api") else ""
        code = frame.f_code
        if not class_name and "." in code.co_qualname and "<locals>" not in code.co_qualname:
            class_name = code.co_qualname.rsplit(".", 1)[0]
        key = (module, class_name, code.co_qualname, code.co_firstlineno)
        self.counts[key] += 1
        parent = frame.f_back
        if parent:
            caller = parent.f_globals.get("__name__", "")
            if caller.startswith("hinaa_api"):
                self.edges[(caller, module)] += 1

    def start(self):
        threading.setprofile_all_threads(self.profile)

    def stop(self):
        threading.setprofile_all_threads(None)
        self.seen.clear()
        return {
            "calls": [
                {"module": m, "class": c, "function": f, "line": line, "count": n}
                for (m, c, f, line), n in sorted(self.counts.items())
            ],
            "edges": [
                {"from": a, "to": b, "count": n}
                for (a, b), n in sorted(self.edges.items())
            ],
        }


def source_digest():
    digest = hashlib.sha256()
    for path in sorted(SOURCE.rglob("*.py")):
        digest.update(path.relative_to(SOURCE).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def run_flow(flow, output):
    # Import only after opting in and isolating every default runtime store.
    state = REPO / ".runtime" / "p1c-state" / (flow + "-" + uuid4().hex)
    state.mkdir(parents=True)
    os.chdir(state)
    sys.path.insert(0, str(API_ROOT))
    sys.dont_write_bytecode = True
    for key in list(os.environ):
        if any(part in key.upper() for part in ("API_KEY", "API_KEYS", "ACCESS_TOKEN")):
            os.environ[key] = ""
    os.environ.update({
        "HINAA_PROVIDER_MODE": "mock", "HINAA_AUTH_MODE": "dev",
        "HINAA_DATA_DIR": str(state / "data"),
        "HINAA_DATABASE_URL": "sqlite+pysqlite:///" + str(state / "runtime.db"),
        "HINAA_LOCAL_WORKSPACE_DIR": str(state / "workspace"),
        "HINAA_SCREENSHOT_DIR": str(state / "screenshots"),
        "HINAA_ASSET_STORE_DIR": str(state / "assets"),
        "HINAA_IDENTITY_PATH": str(state / "identity.json"),
        "HINAA_PERSISTENCE_ENABLED": "true", "HINAA_VMC_PORT": "0",
        "HINAA_REMINDER_SCHEDULER_ENABLED": "false", "HINAA_NEWS_SCHEDULER_ENABLED": "false",
        "HINAA_AUTOPILOT_SCHEDULER_ENABLED": "true" if flow == "c" else "false",
        "HINAA_AUTOPILOT_TICK_SECONDS": "0.1",
        "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
    })
    blocked = []

    def audit(event, args):
        if event not in {"socket.connect", "socket.getaddrinfo"}:
            return
        address = args[1] if event == "socket.connect" else args[0]
        if event == "socket.connect" and not isinstance(address, tuple):
            return
        host = address[0] if isinstance(address, tuple) else address
        if host in {None, "localhost"}:
            return
        try:
            local = ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = False
        if not local:
            blocked.append(str(host))
            raise RuntimeError("Architecture trace blocks non-loopback network access")

    sys.addaudithook(audit)
    import httpx
    import uvicorn
    from hinaa_api.config import Settings
    from hinaa_api.main import create_app
    from hinaa_api.models import ToolRequest
    from hinaa_api.providers.mock import MockLLMProvider

    marker = "willow-orbit-731"
    observed = {"tool_plan": False, "recall_context_contains_marker": False}
    target = state / "agent-note.txt"

    class OfflineFixture(MockLLMProvider):
        async def create_plan(self, text, companion_id, language, history, prompt=None):
            result = await super().create_plan(text, companion_id, language, history, prompt)
            if "ARCH_AGENT" in text:
                result.value.toolRequests = [
                    ToolRequest(toolName="file_write", parameters={"file_path": str(target), "content": "offline-agent-proof"}),
                    ToolRequest(toolName="file_read", parameters={"file_path": str(target)}),
                ]
                observed["tool_plan"] = True
            if "ARCH_RECALL" in text:
                observed["recall_context_contains_marker"] = marker in repr(prompt)
                if observed["recall_context_contains_marker"]:
                    result.value.displayText = result.value.spokenText = "Saved preference: " + marker
            return result

    app = create_app(Settings(_env_file=None))
    # Only the model is scripted. Routers, policy, runtime, stores and tool handlers are real.
    app.state.service.router.mock_llm = OfflineFixture()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    while not server.started and thread.is_alive() and time.monotonic() < deadline:
        time.sleep(0.02)
    if not server.started:
        raise RuntimeError("Local API did not start")
    trace = CallTrace()
    evidence = []
    client = httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"X-HINAA-Dev-User": "architecture-owner"}, timeout=45, trust_env=False)

    def call(method, path, body=None):
        response = client.request(method, path, json=body)
        if response.status_code == 409 and path == "/v1/tools/execute":
            assert body["toolName"] in {"file_write", "file_read"}
            assert body["parameters"]["file_path"] == str(target)
            challenge = response.json()
            assert challenge["code"] == "TOOL_APPROVAL_REQUIRED"
            evidence.append({"method": method, "path": path, "status": 409, "fixture_approval_required": True})
            call("POST", "/v1/tools/approvals/confirm", {"approvalToken": challenge["approvalToken"]})
            return call(method, path, {**body, "approvalToken": challenge["approvalToken"]})
        if response.status_code >= 400:
            raise RuntimeError(f"{method} {path}: {response.status_code} {response.text[:800]}")
        evidence.append({"method": method, "path": path, "status": response.status_code})
        return response.json()

    def turn(text, conversation):
        response = client.post("/v1/conversations/turns:stream", json={
            "sessionId": conversation, "conversationId": conversation,
            "text": text, "companionId": "hinaa", "providerMode": "mock", "language": "en-US",
        })
        response.raise_for_status()
        events = [json.loads(line) for line in response.text.splitlines() if line]
        errors = [e for e in events if e["type"] == "error"]
        if errors:
            raise RuntimeError(str(errors))
        plan = next(e["plan"] for e in reversed(events) if e["type"] == "plan")
        evidence.append({"method": "POST", "path": "/v1/conversations/turns:stream", "status": response.status_code,
                         "conversation": conversation, "event_types": dict(Counter(e["type"] for e in events)),
                         "tool_names": [t["toolName"] for t in plan["toolRequests"]]})
        return plan

    started = time.perf_counter()
    trace.start()
    try:
        if flow == "a":
            turn("How are you feeling today?", "trace-casual")
        elif flow == "b":
            plan = turn("/agent ARCH_AGENT prepare the local note and inspect its content.", "trace-agent")
            assert observed["tool_plan"]
            evidence.append({"model_proposals_after_chat_gate": [r["toolName"] for r in plan["toolRequests"]],
                             "note": "Direct client tool requests below exercise the real tool API; they are not autonomous model dispatch."})
            requested = [
                {"toolName": "file_write", "parameters": {"file_path": str(target), "content": "offline-agent-proof"}},
                {"toolName": "file_read", "parameters": {"file_path": str(target)}},
            ]
            results = []
            for req in requested:
                result = call("POST", "/v1/tools/execute", {
                    "toolName": req["toolName"], "parameters": req["parameters"],
                    "conversationId": "trace-agent", "idempotencyKey": "trace-" + req["toolName"],
                })
                results.append({"tool": req["toolName"], "result": result})
            assert target.read_text(encoding="utf8") == "offline-agent-proof"
            assert "offline-agent-proof" in json.dumps(results)
            evidence.append({"real_tool_results": results, "file_content_verified": True})
            # Also measure the separate swarm facade; its tool results are simulations.
            task = call("POST", "/api/agents/tasks", {"goal": "write file and test code", "execution_mode": "FLAT_MULTI_AGENT", "user_id": "architecture-owner"})
            task_id = task["task"]["task_id"]
            result = call("POST", f"/api/agents/tasks/{task_id}/run")
            evidence.append({"separate_swarm_result": result})
        elif flow == "c":
            schedule = call("POST", "/api/autopilot/schedules", {
                "name": "offline continuation", "goal": "Continue the local checkpoint",
                "schedule_type": "ONE_SHOT", "max_runs": 1,
                "metadata": {"workflow_type": "project_continuation", "checkpoint_data": {"pending_steps": ["inspect saved context"]}},
            })["schedule"]
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                jobs = call("GET", "/api/autopilot/jobs")
                rows = jobs.get("jobs", []) if isinstance(jobs, dict) else jobs
                matched = [j for j in rows if j["schedule_id"] == schedule["schedule_id"]]
                if matched and matched[0]["status"] in {"COMPLETED", "FAILED", "CANCELLED"}:
                    break
                time.sleep(0.1)
            assert matched and matched[0]["status"] == "COMPLETED", matched
            evidence.append({"scheduled_job": matched[0]})
        elif flow == "d":
            turn("I am saving a project preference for later.", "trace-memory-a")
            saved = call("POST", "/v1/privacy/memories", {"content": "Architecture preference is " + marker, "category": "preference", "sourceTurnRef": "trace-memory-a"})
            plan = turn("ARCH_RECALL What project preference did I save?", "trace-memory-b")
            assert observed["recall_context_contains_marker"]
            assert marker in plan["displayText"]
            evidence.append({"memory_saved": saved, "recall_verified_from_assembled_prompt": True, "distinct_conversations": ["trace-memory-a", "trace-memory-b"]})
    finally:
        counts = trace.stop()
        elapsed = time.perf_counter() - started
        client.close()
        server.should_exit = True
        thread.join(timeout=20)
    assert not thread.is_alive()
    # Paths and random IDs are fixture artifacts, not architecture identifiers.
    raw = json.dumps({"flow": flow, "elapsed_seconds": round(elapsed, 3), **counts, "evidence": evidence,
                      "provider_fixture": observed, "blocked_nonloopback_hosts": sorted(set(blocked))}, ensure_ascii=False)
    raw = raw.replace(json.dumps(str(state))[1:-1], "<STATE>")
    output.write_text(raw, encoding="utf8")



def export_evidence(report, directory):
    """Keep complete function/edge counts in reviewable CSV, not giant JSON diffs."""
    directory.mkdir(parents=True, exist_ok=True)
    classes = Counter()
    with (directory / "p1c-calls.csv").open("w", encoding="utf8", newline="") as handle:
        writer = csv.writer(handle, lineterminator=chr(10))
        writer.writerow(["flow", "module", "class", "function", "line", "calls"])
        for flow in report["flows"]:
            for row in flow["calls"]:
                writer.writerow([flow["flow"], row["module"], row["class"], row["function"], row["line"], row["count"]])
                classes[(flow["flow"], row["module"], row["class"])] += row["count"]
    with (directory / "p1c-classes.csv").open("w", encoding="utf8", newline="") as handle:
        writer = csv.writer(handle, lineterminator=chr(10))
        writer.writerow(["flow", "module", "class", "calls"])
        writer.writerows([*key, count] for key, count in sorted(classes.items()))
    with (directory / "p1c-edges.csv").open("w", encoding="utf8", newline="") as handle:
        writer = csv.writer(handle, lineterminator=chr(10))
        writer.writerow(["flow", "caller_module", "callee_module", "calls"])
        for flow in report["flows"]:
            writer.writerows([flow["flow"], row["from"], row["to"], row["count"]] for row in flow["edges"])
    metadata = {**report, "flows": [{key: value for key, value in flow.items() if key not in {"calls", "edges"}} for flow in report["flows"]]}
    (directory / "p1c-trace.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf8")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--flow", choices=["a", "b", "c", "d"])
    parser.add_argument("--export-dir", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if os.environ.get("HINAA_ARCH_TRACE") != "1":
        parser.error("Tracing is off. Set HINAA_ARCH_TRACE=1 explicitly.")
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    if args.flow:
        run_flow(args.flow, output)
        return
    flows = []
    for flow in "abcd":
        part = output.with_name(output.stem + "-" + flow + ".json")
        subprocess.run([sys.executable, str(Path(__file__).resolve()), "--flow", flow, "--output", str(part)], check=True)
        flows.append(json.loads(part.read_text(encoding="utf8")))
    report = {
        "base_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip(),
        "runtime_source_sha256": source_digest(), "python": sys.version.split()[0],
        "method": "CPython profile first-frame entries; coroutine resumes deduplicated; startup excluded; all API threads included",
        "flows": flows,
    }
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    if args.export_dir:
        export_evidence(report, args.export_dir.resolve())
    print("Four API flows verified:", output)


if __name__ == "__main__":
    main()
