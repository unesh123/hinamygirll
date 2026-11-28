import pytest
from fastapi.testclient import TestClient

from hinaa_api.cognitive.steering import (
    SteeringController,
    get_steering_controller,
)
from hinaa_api.config import Settings
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.main import create_app


def test_steering_interrupt_and_resume_lifecycle():
    """Verify barge-in interrupts, cancellation flags, and redirected task resumption."""
    ctrl = SteeringController()
    session_id = "sess_steer_001"

    assert ctrl.is_interrupted(session_id) is False

    # 1. Trigger barge-in interrupt
    interrupted = ctrl.interrupt(session_id, reason="User barge-in: stop long task")
    assert interrupted is True
    assert ctrl.is_interrupted(session_id) is True

    # 2. Resume with redirected prompt guidance
    resumed = ctrl.resume(session_id, redirection="Skip video render; write documentation instead.")
    assert resumed is True
    assert ctrl.is_interrupted(session_id) is False

    # 3. Consume redirection
    redir = ctrl.get_redirection(session_id)
    assert redir == "Skip video render; write documentation instead."
    assert ctrl.get_redirection(session_id) is None


def test_clarification_question_lifecycle():
    """Verify non-blocking clarifying questions can be dispatched, queried, and answered."""
    ctrl = SteeringController()
    session_id = "sess_clarify_002"

    # 1. Ask clarifying question
    q = ctrl.ask_clarification(
        session_id=session_id,
        prompt="Which frontend framework should I use for the project?",
        options=["(Recommended) React + Vite", "Next.js", "Astro"],
        allow_multiple=False,
    )
    assert q.question_id.startswith("clar_")
    assert q.status == "pending"
    assert len(q.options) == 3

    # 2. Check pending queue
    pending = ctrl.get_pending_clarifications(session_id)
    assert len(pending) == 1
    assert pending[0].question_id == q.question_id

    # 3. User answers card
    answered = ctrl.answer_clarification(q.question_id, answers=["(Recommended) React + Vite"])
    assert answered is True
    assert q.status == "answered"
    assert q.selected_answers == ["(Recommended) React + Vite"]

    # 4. Pending queue now empty
    assert len(ctrl.get_pending_clarifications(session_id)) == 0


def test_steering_rest_endpoints():
    """Verify REST API endpoints for human-in-the-loop steering."""
    settings = Settings(
        provider_mode="auto",
        claude_api_key="sk-test",
        gemini_api_key="test",
        api_token="test",
        auth_mode="dev",
        workspace_root=".",
    )
    app = create_app(settings)
    client = TestClient(app)
    token = get_hina_token(create=False)
    headers = {"X-HINA-Token": token}
    sess_id = "endpoint_sess_steer"

    # 1. POST /v1/steer/interrupt
    r_intr = client.post(
        "/v1/steer/interrupt",
        json={"session_id": sess_id, "reason": "User spoke during turn"},
        headers=headers,
    )
    assert r_intr.status_code == 200
    assert r_intr.json()["interrupted"] is True

    # 2. POST /v1/steer/resume
    r_res = client.post(
        "/v1/steer/resume",
        json={"session_id": sess_id, "redirection": "Switch to fast mode"},
        headers=headers,
    )
    assert r_res.status_code == 200
    assert r_res.json()["resumed"] is True

    # 3. POST /v1/steer/clarify
    r_clar = client.post(
        "/v1/steer/clarify",
        json={
            "session_id": sess_id,
            "prompt": "Choose deployment target",
            "options": ["Vercel", "Local Host", "Docker"],
        },
        headers=headers,
    )
    assert r_clar.status_code == 200
    qid = r_clar.json()["question"]["question_id"]

    # 4. GET /v1/steer/clarifications/{session_id}
    r_list = client.get(f"/v1/steer/clarifications/{sess_id}", headers=headers)
    assert r_list.status_code == 200
    assert r_list.json()["count"] >= 1

    # 5. POST /v1/steer/clarifications/{question_id}/answer
    r_ans = client.post(
        f"/v1/steer/clarifications/{qid}/answer",
        json={"answer": "Vercel"},
        headers=headers,
    )
    assert r_ans.status_code == 200
    assert r_ans.json()["answered"] is True

    # 6. Blocked without auth token
    r_unauth = client.post("/v1/steer/interrupt", json={"session_id": sess_id})
    assert r_unauth.status_code == 401
