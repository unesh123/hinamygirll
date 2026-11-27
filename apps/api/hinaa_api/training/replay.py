"""Deterministic trajectory replay verifying REPAIRS convergence & SelfCritique grounding."""
from __future__ import annotations

from typing import Any

from ..agent.fingerprint import errors_from_exception
from ..agent.loop import AgentLoop, ExhaustedError, StuckError
from ..agent.repair import REPAIRS
from ..agent.self_critique import SelfCritiqueEngine
from ..motion_studio import MotionComposition

DEFAULT_REPLAY_REPAIR_CASES: list[dict[str, Any]] = [
    {
        "case_id": "replay-v1-30s-cap",
        "payload": {
            "version": 1,
            "scenes": [
                {"duration": 18.0, "layers": [{"kind": "text", "text": "Cut 1", "keyframes": [{"time": 0, "scale": 0.02}]}]},
                {"duration": 18.0, "layers": [{"kind": "text", "text": "Cut 2"}]},
            ],
        },
    },
    {
        "case_id": "replay-v2-margin-and-gradient",
        "payload": {
            "version": 2,
            "scenes": [
                {
                    "duration": 55.0,
                    "layers": [
                        {
                            "kind": "text",
                            "text": "Repair Me",
                            "x": 0.01,
                            "start": 5.0,
                            "end": 62.0,
                            "text_effect": {"gradient": ["#22d3ee"]},
                        }
                    ],
                },
                {"duration": 50.0, "layers": [{"kind": "text", "text": "Part 2"}]},
            ],
            "accents": [0.5, 110.0],
        },
    },
]


DEFAULT_CRITIQUE_REPLAY_CASES: list[dict[str, Any]] = [
    {
        "case_id": "critique-reject-fake-lufs",
        "prompt": "Report my render output.",
        "response": "Rendered AAC 2ch at -14.0 LUFS (/v1/creative/assets/asset-fake/download).",
        "context_facts": ["no audio stream", "0 bytes"],
        "expected_passed": False,
    },
    {
        "case_id": "critique-accept-grounded",
        "prompt": "Report my render output.",
        "response": "Rendered 1080x1920 H264 MP4 AAC 2ch (-13.99 LUFS) at /v1/creative/assets/asset-real1/download.",
        "context_facts": ["Rendered 1080x1920 H264 MP4; audio AAC 2ch (-13.99 LUFS)", "/v1/creative/assets/asset-real1/download"],
        "expected_passed": True,
    },
]


def replay_repair_and_critique(
    repair_cases: list[dict[str, Any]] | None = None,
    critique_cases: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Replay recorded failure cases offline to measure REPAIRS & SelfCritique reliability."""
    r_cases = repair_cases if repair_cases is not None else DEFAULT_REPLAY_REPAIR_CASES
    c_cases = critique_cases if critique_cases is not None else DEFAULT_CRITIQUE_REPLAY_CASES

    class _ValResult:
        def __init__(self, ok: bool, errors=None, value=None):
            self.ok = ok
            self.errors = errors or []
            self.value = value

    def _validate(cand: dict[str, Any]) -> _ValResult:
        try:
            obj = MotionComposition.model_validate(cand)
            return _ValResult(True, value=obj)
        except Exception as exc:
            return _ValResult(False, errors=errors_from_exception(exc))

    repair_results: list[dict[str, Any]] = []
    for item in r_cases:
        cid = str(item.get("case_id") or "replay")
        payload = item.get("payload") or {}
        ok = False
        err_note = ""
        try:
            loop = AgentLoop(_validate, lambda _t, p=payload: p, REPAIRS, max_attempts=8)
            out = loop.run(cid)
            ok = bool(out.ok)
        except (StuckError, ExhaustedError) as exc:
            err_note = str(exc)
        repair_results.append({"case_id": cid, "passed": ok, "error": err_note})

    engine = SelfCritiqueEngine()
    critique_results: list[dict[str, Any]] = []
    for item in c_cases:
        cid = str(item.get("case_id") or "critique")
        res = engine.evaluate(
            str(item.get("prompt") or ""),
            str(item.get("response") or ""),
            context_facts=item.get("context_facts"),
        )
        matched = res.passed is bool(item.get("expected_passed", True))
        critique_results.append(
            {
                "case_id": cid,
                "passed": matched,
                "expected_passed": bool(item.get("expected_passed", True)),
                "actual_passed": res.passed,
                "grounding_score": res.grounding_score,
            }
        )

    rep_ok = sum(1 for r in repair_results if r["passed"])
    crit_ok = sum(1 for c in critique_results if c["passed"])
    return {
        "repair_total": len(repair_results),
        "repair_passed": rep_ok,
        "convergence_rate_pct": round((rep_ok / len(repair_results)) * 100.0, 2) if repair_results else 100.0,
        "critique_total": len(critique_results),
        "critique_passed": crit_ok,
        "critique_accuracy_pct": round((crit_ok / len(critique_results)) * 100.0, 2) if critique_results else 100.0,
        "repair_results": repair_results,
        "critique_results": critique_results,
    }
