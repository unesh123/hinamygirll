"""Profile SQLite policy decisions with audit writes enabled.

The percentile convention matches S15-71. Initialization is outside samples.
Uses an isolated local database and ephemeral signing key, without network calls.
"""

from __future__ import annotations

import argparse
import cProfile
import hashlib
import json
import os
import platform
import pstats
import re
import sqlite3
import sys
import tempfile
import time
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("--samples must be positive")
    api_root = args.api_root.resolve()
    sys.path.insert(0, str(api_root))
    directory = Path(tempfile.mkdtemp(prefix="hina-policy-profile-"))
    os.environ["HINAA_AUTOPILOT_DB"] = str(directory / "global.db")
    os.environ["HINAA_DATABASE_URL"] = "sqlite+pysqlite:///" + (directory / "app.db").as_posix()
    from hinaa_api.security.store import SecurityStore
    from hinaa_api.security.audit import AuditChainLogger
    from hinaa_api.security.approvals import ApprovalCeremonyManager
    from hinaa_api.security.pdp import PolicyDecisionPoint
    from hinaa_api.security.contracts import SecuritySubject, SecurityRole, PolicyContext, DecisionEffect

    counts = dict(connect=0, sql=0, commit=0)
    elapsed = dict(connect=0.0, sql=0.0, commit=0.0)

    class TimedConnection(sqlite3.Connection):
        def execute(self, *arguments, **keywords):
            start = time.perf_counter()
            try:
                return super().execute(*arguments, **keywords)
            finally:
                counts["sql"] += 1
                elapsed["sql"] += time.perf_counter() - start

        def commit(self):
            start = time.perf_counter()
            try:
                return super().commit()
            finally:
                counts["commit"] += 1
                elapsed["commit"] += time.perf_counter() - start

    original_connect = sqlite3.connect

    def connect(*arguments, **keywords):
        start = time.perf_counter()
        try:
            return original_connect(*arguments, **keywords, factory=TimedConnection)
        finally:
            counts["connect"] += 1
            elapsed["connect"] += time.perf_counter() - start

    sqlite3.connect = connect
    store = None
    try:
        signing_key = os.urandom(32)
        store = SecurityStore(directory / "security.db")
        audit = AuditChainLogger(store=store, signing_key=signing_key)
        pdp = PolicyDecisionPoint(
            store=store,
            audit_logger=audit,
            ceremony_mgr=ApprovalCeremonyManager(store=store, signing_key=signing_key),
        )
        context = PolicyContext(
            subject=SecuritySubject(user_id="bench", tenant_id="profile", role=SecurityRole.OWNER),
            action="goals:read",
            resource="profile-goal",
        )
        for key in counts:
            counts[key] = 0
            elapsed[key] = 0.0
        samples = []
        profile = cProfile.Profile()
        profile.enable()
        for _ in range(args.samples):
            start = time.perf_counter()
            assert pdp.evaluate(context).effect == DecisionEffect.ALLOW
            samples.append((time.perf_counter() - start) * 1000)
        profile.disable()
        samples.sort()
        statistics = pstats.Stats(profile)
        hot = sorted(statistics.stats.items(), key=lambda item: item[1][3], reverse=True)[:12]
        result = {
            "samples": args.samples,
            "python": platform.python_version(),
            "system": platform.system(),
            "sqlite": sqlite3.sqlite_version,
            "storeSourceSha256": hashlib.sha256(
                (api_root / "hinaa_api/security/store.py")
                .read_text(encoding="utf-8")
                .encode("utf-8")
            ).hexdigest(),
            "p50Ms": samples[len(samples) // 2],
            "p95Ms": samples[min(int(len(samples) * 0.95), len(samples) - 1)],
            "maxMs": samples[-1],
            "calls": counts.copy(),
            "timeMs": {key: value * 1000 for key, value in elapsed.items()},
            "profile": [
                {
                    "function": re.sub(
                        r"0x[0-9a-fA-F]+",
                        "<address>",
                        Path(location[0]).name + ":" + str(location[1]) + ":" + location[2],
                    ),
                    "calls": metrics[1],
                    "cumulativeMs": metrics[3] * 1000,
                }
                for location, metrics in hot
            ],
        }
        verification = audit.verify_chain()
        assert verification["is_valid"] and verification["total_records"] == args.samples
        result["auditRecords"] = verification["total_records"]
        result["auditChainValid"] = verification["is_valid"]
    finally:
        if store is not None and hasattr(store, "close"):
            store.close()
        sqlite3.connect = original_connect
    output = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
