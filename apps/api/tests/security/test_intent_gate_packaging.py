"""Defect 1: the intent gate must ship inside the hinaa_api package.

The Docker image copies only apps/api/hinaa_api to /app. services.py imported
the top-level module ``hinaa_intent_gate`` (apps/api/hinaa_intent_gate.py), so
every streamed chat in the container died with ModuleNotFoundError.
"""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

API_ROOT = Path(__file__).resolve().parents[2]
PACKAGE = API_ROOT / "hinaa_api"


def test_no_package_module_imports_the_top_level_gate() -> None:
    offenders: list[str] = []
    for path in PACKAGE.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8-sig", errors="replace"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == "hinaa_intent_gate":
                offenders.append(f"{path.relative_to(API_ROOT)}:{node.lineno}")
            elif isinstance(node, ast.Import) and any(a.name.split(".")[0] == "hinaa_intent_gate" for a in node.names):
                offenders.append(f"{path.relative_to(API_ROOT)}:{node.lineno}")
    assert offenders == [], f"hinaa_api must not import the out-of-package gate: {offenders}"


def test_backward_compat_shim_is_the_packaged_module() -> None:
    import hinaa_intent_gate

    from hinaa_api import intent_gate_regex

    assert hinaa_intent_gate is intent_gate_regex
    assert hinaa_intent_gate.decide is intent_gate_regex.decide
    from hinaa_intent_gate import Intent, _check_image_proposal  # noqa: F401  (private names keep working)


def test_gate_and_services_import_with_only_the_package_on_path(tmp_path: Path) -> None:
    """Mirror the image: /app holds hinaa_api and nothing else from apps/api."""
    app_dir = tmp_path / "app"
    shutil.copytree(PACKAGE, app_dir / "hinaa_api", ignore=shutil.ignore_patterns("__pycache__"))
    code = (
        "import sys, importlib.util\n"
        "assert importlib.util.find_spec('hinaa_intent_gate') is None, 'top-level gate leaked onto the path'\n"
        "from hinaa_api.intent_gate_regex import Intent, decide\n"
        "assert decide('remind me tomorrow at 8 to call Sile').intent == Intent.REMINDER_CREATE\n"
        "import hinaa_api.services\n"
        "print('ok')\n"
    )
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["PYTHONPATH"] = str(app_dir)
    result = subprocess.run(
        [sys.executable, "-I", "-c", "import sys; sys.path.insert(0, %r); exec(%r)" % (str(app_dir), code)],
        cwd=app_dir,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stderr[-4000:]
    assert result.stdout.strip().endswith("ok")


@pytest.mark.asyncio
async def test_create_live_plan_reaches_the_gate_without_top_level_module(monkeypatch) -> None:
    """The streamed path (create_live_plan) must not need ``hinaa_intent_gate``."""
    from hinaa_api.config import Settings
    from hinaa_api.models import TurnRequest
    from hinaa_api.services import ConversationService

    real_import = __import__

    def guarded_import(name, *args, **kwargs):
        if name == "hinaa_intent_gate" or name.startswith("hinaa_intent_gate."):
            raise ModuleNotFoundError("No module named 'hinaa_intent_gate'")
        return real_import(name, *args, **kwargs)

    monkeypatch.delitem(sys.modules, "hinaa_intent_gate", raising=False)
    monkeypatch.setattr("builtins.__import__", guarded_import)
    service = ConversationService(Settings(HINAA_PROVIDER_MODE="mock", _env_file=None))
    service.rag_service = None
    service.advanced_memory = None

    async def emit(_delta: str) -> None:
        return None

    result = await service.create_live_plan(
        TurnRequest(text="stop", sessionId="packaging-check", providerMode="mock"), emit
    )
    assert result.value.displayText


def test_dockerfile_copies_the_package_that_now_holds_the_gate() -> None:
    dockerfile = API_ROOT.parents[1] / "Dockerfile"
    if not dockerfile.exists():
        pytest.skip("Dockerfile not present next to this checkout")
    text = dockerfile.read_text(encoding="utf-8")
    assert "COPY apps/api/hinaa_api /app/hinaa_api" in text
    assert (PACKAGE / "intent_gate_regex.py").exists()
