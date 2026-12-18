"""Snapshot original API contracts without starting lifespan/background jobs.

Usage: python scripts/snapshot_module_contracts.py API_ROOT OUTPUT_JSON
Run once at the merged baseline and once at the split worktree, using the same
interpreter/environment. Storage is redirected to a fresh temporary directory.
No hosted model or paid provider is invoked.
"""

from __future__ import annotations

import importlib
import inspect
import json
import os
import sys
import tempfile
from pathlib import Path


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: snapshot_module_contracts.py API_ROOT OUTPUT_JSON")
    api = Path(sys.argv[1]).resolve()
    output = Path(sys.argv[2])
    sys.path.insert(0, str(api))
    state = Path(tempfile.mkdtemp(prefix="hina-p1g-contracts-"))
    for key in list(os.environ):
        if "API_KEY" in key.upper() or "API_KEYS" in key.upper():
            os.environ[key] = ""
    os.environ.update(
        HINAA_AUTH_MODE="dev",
        HINAA_PROVIDER_MODE="mock",
        HINAA_PERSISTENCE_ENABLED="true",
        HINAA_APPROVAL_SIGNING_KEY="42" * 32,
        HINAA_DATABASE_URL="sqlite+pysqlite:///" + str(state / "api.db"),
        HINAA_DATA_DIR=str(state / "data"),
        HINAA_IDENTITY_PATH=str(state / "identity.json"),
        HINAA_LOCAL_WORKSPACE_DIR=str(state / "workspace"),
        HINAA_VMC_PORT="0",
        HINAA_REMINDER_SCHEDULER_ENABLED="false",
        HINAA_NEWS_SCHEDULER_ENABLED="false",
        HINAA_AUTOPILOT_SCHEDULER_ENABLED="false",
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
    )
    from hinaa_api.main import app
    from hinaa_api.config import Settings

    targets = (
        "main",
        "services",
        "config",
        "dialogue_state",
        "memory.durable",
        "tools.computer_operator",
        "tools.browser_automation",
        "providers.elevenlabs",
    )
    exports = {}
    star_exports = {}
    for target in targets:
        module = importlib.import_module("hinaa_api." + target)
        exports[target] = {}
        star_exports[target] = sorted(
            getattr(module, "__all__", [name for name in vars(module) if not name.startswith("_")])
        )
        for name, value in vars(module).items():
            if (inspect.isfunction(value) or inspect.isclass(value)) and getattr(
                value, "__module__", None
            ) == module.__name__:
                try:
                    sig = str(inspect.signature(value)).replace("_legacy.", "")
                except ValueError, TypeError:
                    sig = None
                exports[target][name] = {"qualname": value.__qualname__, "signature": sig}
    routes = [
        {
            "path": getattr(r, "path", None),
            "methods": sorted(getattr(r, "methods", []) or []),
            "name": getattr(r, "name", None),
            "status": getattr(r, "status_code", None),
            "include_in_schema": getattr(r, "include_in_schema", None),
        }
        for r in app.routes
    ]
    validators = Settings.__pydantic_decorators__
    validator_order = {
        kind: [
            {
                "name": name,
                "qualname": decorator.func.__qualname__,
                "mode": getattr(decorator.info, "mode", None),
            }
            for name, decorator in getattr(validators, kind).items()
        ]
        for kind in ("model_validators", "field_validators")
    }
    data = {
        "routes": routes,
        "openapi": app.openapi(),
        "settings": Settings.model_json_schema(),
        "exports": exports,
        "settingsValidators": validator_order,
        "starExports": star_exports,
    }
    output.write_text(
        json.dumps(data, sort_keys=True, indent=2, default=str) + "\n", encoding="utf8"
    )
    print(
        json.dumps(
            {
                "output": str(output),
                "routes": len(routes),
                "openapiPaths": len(data["openapi"]["paths"]),
                "settingsFields": len(Settings.model_fields),
            }
        )
    )


if __name__ == "__main__":
    main()
