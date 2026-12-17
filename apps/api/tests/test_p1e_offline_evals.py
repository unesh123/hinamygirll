"""Ten offline multi-step tasks through the actual chat API and effect log."""

import pytest
from scripts.eval_p1e_offline import CASES, evaluate_case


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_offline_multistep_task(client, case):
    root = client.app.state.settings.local_workspace_dir / case["id"]
    result = evaluate_case(client, case, root)
    assert result["passed"], str(result)
    assert result["steps"] >= 2 and result["modelCalls"] >= 3
