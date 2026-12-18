"""Freeze coverage before implementation; quality results are reported, not fabricated."""
import json
from pathlib import Path

def test_frozen_memory_v2_coverage():
    cases=json.loads((Path(__file__).parent/"evals/memory_v2.json").read_text(encoding="utf8"))["cases"]
    assert len(cases)==30
    assert len({c["id"] for c in cases})==30
    assert sum(c["language"]!="en" for c in cases)>=10
    assert sum(c["paraphrased"] for c in cases)>=10
    assert sum(c["kind"]=="contradiction" for c in cases)==5
    assert sum(c["kind"]=="deletion" for c in cases)==5
