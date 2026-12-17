from pathlib import Path
from hinaa_api.harness.repository_memory import RepositoryMemoryManager

def test_canonical_plan_is_loaded_by_harness():
    root = Path(__file__).resolve().parents[3]
    plan = root / ".hina" / "active-plan.md"
    content = plan.read_text(encoding="utf-8")
    assert len(content) <= 1500
    assert "Phase 1 item #2" in content
    assert "Never silently replace" in content
    manager = RepositoryMemoryManager(root)
    assert content in manager.load_memory_context().values()
    assert content.strip() in manager.compile_prompt_block()
    pointer = (root / "active-plan.md").read_text(encoding="utf-8")
    assert ".hina/active-plan.md" in pointer
    assert len(pointer) < 300
