"""One provider selector drives both cost classification and actual web_search dispatch."""

from contextvars import ContextVar
from ..errors import HinaaError

active_tool_settings = ContextVar("active_tool_settings", default=None)


def effective_search_provider(settings):
    choice = settings.web_search_provider
    if choice != "auto":
        return choice
    if settings.bright_data_api_key and settings.bright_data_api_key.get_secret_value().strip():
        return "bright_data"
    if settings.exa_configured:
        return "exa"
    if settings.youcom_configured:
        return "youcom"
    return "free"


def search_settings():
    from ..config import get_settings

    return active_tool_settings.get() or get_settings()


class PaidSearchApprovalRequired(HinaaError):
    def __init__(self):
        super().__init__(
            "APPROVAL_REQUIRED",
            "Paid web search requires approval. Start an agent search to review and approve it.",
            409,
            user_action_required=True,
        )
