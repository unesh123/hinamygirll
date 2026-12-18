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


def test_memory_v2_cases_have_not_changed_since_eval_first_commit():
    import hashlib
    data=json.loads((Path(__file__).parent/"evals/memory_v2.json").read_text(encoding="utf8"))
    canonical=json.dumps(data,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()
    assert hashlib.sha256(canonical).hexdigest()=='1cc57bdfe29c9cc5de2b2abcbd2e9cdb0f9e9eab883d892999749d2124b26dfd'
