import pytest
from scripts.eval_p1f_memory import CASES, evaluate_case


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_memory_eval(client, case):
    assert evaluate_case(client, case)["passed"]
