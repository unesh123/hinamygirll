"""Client side of the server-issued tool approval handshake, for tests.

High-risk tools answer the first /v1/tools/execute with 409
``approval_required`` and a single-use token; the approved call re-posts the
same body with ``approvalToken``. Tests that exercise such a tool for some
other reason (idempotency, durability, argument checks) go through this.
"""

from __future__ import annotations

from typing import Any


def execute_with_approval(client: Any, body: dict[str, Any], *, path: str = "/v1/tools/execute", **kwargs: Any):
    first = client.post(path, json=body, **kwargs)
    if first.status_code != 409:
        return first
    payload = first.json()
    if payload.get("status") != "approval_required":
        return first
    return client.post(path, json={**body, "approvalToken": payload["approvalToken"]}, **kwargs)
