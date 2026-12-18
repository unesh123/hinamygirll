"""Moved definitions; public import paths are preserved by hinaa_api.main."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def _correlation_id(value: str | None) -> str:
    try:
        return str(_legacy.UUID(value)) if value else str(_legacy.uuid4())
    except ValueError:
        return str(_legacy.uuid4())


def _routing_truth(settings: _legacy.Settings, requested_mode: str) -> dict[str, _legacy.Any]:
    """Who actually answered, as opposed to who this deployment is configured for.

    `mode` answers "what did the owner ask for?". It stayed "claude" through weeks in
    which every answer came from a flash-tier fallback, so any badge built from it
    lied about the brain behind her voice. This reads the ledger of calls that
    really happened, so a green routing statement costs a real answered turn.
    """
    answered = _legacy.newest_success()
    requested = _legacy.newest_verdict(
        _legacy.aliases_for(requested_mode),
        fingerprints=_legacy.fingerprints_for(settings, requested_mode),
    )
    if _legacy.is_local_brain(requested_mode):
        # An in-process brain needs no socket, so configuration does prove it, and
        # the absence of ledger records means nobody has asked it anything yet.
        served_requested = requested_mode
        reason = f"{requested_mode} answers in-process and needs no live call to prove it."
    else:
        served_requested = (
            requested_mode
            if answered and _legacy.row_for_brain(answered.brain_id) == requested_mode
            else ""
        )
        reason = answered.message if served_requested else ""
    if not reason:
        if not _legacy.configured(settings, requested_mode):
            reason = (
                f"{requested_mode} is not configured, so it cannot answer; "
                + (f"answers came from {answered.brain_id}." if answered else "nothing has.")
            )
        elif answered is None:
            reason = (
                "No brain has answered a live call recently enough to claim. "
                + (
                    requested.message
                    if requested
                    else f"{requested_mode} has no live-call evidence either."
                )
            )
        elif requested is None:
            reason = (
                f"{requested_mode} has no live-call evidence in this window; "
                f"answers came from {answered.brain_id}."
            )
        else:
            reason = f"{requested.message} Answers came from {answered.brain_id} instead."
    return {
        "answeredBy": (
            {
                "brain": answered.brain_id,
                "row": _legacy.row_for_brain(answered.brain_id),
                "model": answered.model or None,
                "ageSeconds": round(answered.age_seconds, 1),
            }
            if answered
            else None
        ),
        "requestedServed": bool(served_requested),
        "fallback": answered is not None and not served_requested,
        "reason": reason,
    }


def _ledger_response_text(plan: _legacy.Any) -> str | None:
    """The text she actually said, for the turn ledger's stop row."""
    if not isinstance(plan, dict):
        return None
    for key in ("spokenText", "message", "text", "summary"):
        value = plan.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


def _approval_binding(body: _legacy.Any, request: _legacy.Any = None) -> dict[str, _legacy.Any]:
    """Everything the client sends that reaches the tool handler.

    The approval token is bound to this whole dict, not just ``parameters``:
    execute_tool merges attachment ids, reference images, attachments, the
    image URL and the conversation id into the handler call, so approving one
    set and executing another must fail. Identity (userId) is excluded because
    the server overwrites it; idempotency/metadata fields don't reach handlers.
    """
    return {
        "parameters": dict(body.parameters or {}),
        # Same resolution execute_tool uses for the handler call, header included.
        "conversationId": body.conversationId
        or (request.headers.get("X-Conversation-ID") if request is not None else None),
        "attachment_ids": list(body.attachment_ids or []),
        "reference_images": list(body.reference_images or []),
        "attachments": list(body.attachments or []),
        "imageUrl": body.imageUrl,
    }
