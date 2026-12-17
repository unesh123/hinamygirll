"""Offline model only; actual API, AgentRuntime, SQL and file handlers."""

import os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
root = Path(os.environ["HINAA_LOCAL_WORKSPACE_DIR"]).resolve()
root.mkdir(parents=True, exist_ok=True)
counter = Path(os.environ["KILL_TEST_COUNTER"])
targets = {root / "first.txt", root / "second.txt", root / "approved.txt"}


def audit(event, args):
    if event != "open" or not isinstance(args[0], (str, bytes, os.PathLike)):
        return
    try:
        path = Path(os.fsdecode(args[0])).resolve()
    except TypeError, ValueError:
        return
    if (
        path in targets
        and isinstance(args[1], str)
        and any(flag in args[1] for flag in ("w", "a", "+"))
    ):
        descriptor = os.open(counter, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
        try:
            os.write(descriptor, (path.name + "\n").encode())
        finally:
            os.close(descriptor)


sys.addaudithook(audit)
from hinaa_api.main import app
from hinaa_api.providers.mock import MockLLMProvider
from hinaa_api.providers.base import ProviderResult
from hinaa_api.prompts import build_plan_from_text
from hinaa_api.models import ToolRequest
from hinaa_api.tools.registry import registry, ToolDefinition


class Model(MockLLMProvider):
    async def create_plan(self, text, companion_id, language, history, prompt=None):
        plan = build_plan_from_text(
            text="Completed from actual persisted tool receipts.",
            companion_id=companion_id,
            language=language,
            depth="conversational",
        )
        if "external_untrusted_observation" not in prompt.user_contents:
            if os.environ["KILL_AGENT_CASE"] == "between_steps":
                plan.toolRequests = [
                    ToolRequest(
                        toolName="file_write",
                        parameters={"file_path": str(root / name), "content": content},
                    )
                    for name, content in [
                        ("first.txt", "first once"),
                        ("second.txt", "second once"),
                    ]
                ]
            else:
                plan.toolRequests = [ToolRequest(toolName="kill_privileged_fixture", parameters={})]
        return ProviderResult(plan, self.id, 1)


async def privileged(arguments):
    (root / "approved.txt").write_text("approved once", encoding="utf8")
    return {"ok": True}


registry.register(
    ToolDefinition(
        name="kill_privileged_fixture",
        display_name="Offline privileged fixture",
        description="Test only; local write standing in for a gated capability",
        parameters={},
        required_parameters=[],
        risk_tier=4,
    ),
    privileged,
)
app.state.service.router.mock_llm = Model()
from hinaa_api.agency import get_agency_runtime
from hinaa_api.intelligence.heartbeat import heartbeat_daemon

get_agency_runtime().start = lambda: None
heartbeat_daemon.start = lambda: None
import uvicorn

uvicorn.run(
    app,
    host="127.0.0.1",
    port=int(os.environ["KILL_TEST_PORT"]),
    log_level="warning",
    access_log=False,
)
