"""Phase 20: Tests for Always-On Companion & Background Supervisor Daemon."""
from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from hinaa_api.main import create_app
from hinaa_api.integrations.desktop_bridge_auth import get_hina_token
from hinaa_api.multimodal.companion_supervisor import (
    CompanionSupervisor,
    get_companion_supervisor,
)


def test_supervisor_heartbeat_and_status():
    sup = CompanionSupervisor()
    status = sup.get_status()
    assert status["ok"] is True
    assert status["state"]["status"] == "alive"

    hb = sup.heartbeat(client_state="busy")
    assert hb["ok"] is True
    assert hb["status"] == "busy"
    assert hb["uptime_seconds"] >= 0.0


def test_supervisor_notifications_queue():
    sup = CompanionSupervisor()
    notif1 = sup.dispatch_notification(
        kind="wellness",
        title="Hydration Reminder",
        message="Take a sip of water!",
        urgency="low",
    )
    assert notif1.dismissed is False

    notif2 = sup.dispatch_notification(
        kind="milestone",
        title="Autonomous Goal Reached",
        message="Phase 20 completed successfully.",
        urgency="urgent",
    )

    unreads = sup.get_notifications(unread_only=True)
    assert len(unreads) == 2

    # Dismiss notification 1
    dismissed = sup.dismiss_notification(notif1.notification_id)
    assert dismissed is True

    unreads_after = sup.get_notifications(unread_only=True)
    assert len(unreads_after) == 1
    assert unreads_after[0]["notification_id"] == notif2.notification_id


def test_supervisor_api_endpoints():
    app = create_app()
    client = TestClient(app)
    token = get_hina_token(create=False)
    headers = {"X-HINA-Token": token}

    # 1. Heartbeat endpoint
    res_hb = client.post(
        "/v1/companion/supervisor/heartbeat",
        json={"state": "patrol"},
        headers=headers,
    )
    assert res_hb.status_code == 200
    assert res_hb.json()["status"] == "patrol"

    # 2. Dispatch notification
    res_notif = client.post(
        "/v1/companion/supervisor/notify",
        json={
            "kind": "task_completion",
            "title": "All Phases Built",
            "message": "Full system verification ready.",
            "urgency": "normal",
        },
        headers=headers,
    )
    assert res_notif.status_code == 200
    notif_id = res_notif.json()["notification"]["notification_id"]

    # 3. List notifications
    res_list = client.get("/v1/companion/supervisor/notifications", headers=headers)
    assert res_list.status_code == 200
    assert any(n["notification_id"] == notif_id for n in res_list.json()["notifications"])

    # 4. Status endpoint
    res_status = client.get("/v1/companion/supervisor/status", headers=headers)
    assert res_status.status_code == 200
    assert res_status.json()["pending_notifications_count"] >= 1

    # 5. Dismiss notification
    res_dismiss = client.post(f"/v1/companion/supervisor/notifications/{notif_id}/dismiss", headers=headers)
    assert res_dismiss.status_code == 200
    assert res_dismiss.json()["dismissed"] is True
