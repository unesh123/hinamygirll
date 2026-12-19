"""Instance-owner opt-in for tools excluded from the default agent surface."""

from __future__ import annotations

RISKY_TOOLS = frozenset(
    {
        "bypass_engine",
        "captcha_solver",
        "hacker_agent",
        "exploit_memory",
        "uncensored_mode",
        "multi_account",
        "crypto_wallet",
        "proxy_manager",
        "full_pc_control",
        "self_improver",
        "continuous_loop",
        "lead_follower",
    }
)


def enabled(name, settings=None):
    if name not in RISKY_TOOLS:
        return True
    if settings is None:
        from .search_policy import active_tool_settings

        settings = active_tool_settings.get()
        if settings is None:
            from ..config import get_settings

            settings = get_settings()
    return bool(
        getattr(settings, "risky_tools_enabled", False)
        and str(getattr(settings, "risky_tool_owner_id", "") or "").strip()
    )


def owner_verdict(name, settings, owner):
    if name not in RISKY_TOOLS:
        return None
    from .policy import Verdict

    if not enabled(name, settings):
        return Verdict(
            False, "TOOL_DISABLED", "This tool is disabled by the instance's feature flag."
        )
    if not owner or owner != settings.risky_tool_owner_id:
        return Verdict(
            False,
            "TOOL_OWNER_REQUIRED",
            "This tool is restricted to the explicitly configured instance owner.",
        )
    return None
