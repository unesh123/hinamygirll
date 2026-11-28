"""Host credentials available to the current authenticated Hina session."""
from contextvars import ContextVar

integration_access = ContextVar("integration_access", default=frozenset())


def owner_access(auth, settings) -> frozenset[str]:
    if getattr(auth, "mode", None) != "clerk":
        return frozenset()
    allowed = {s.strip() for s in (settings.hinaa_allowed_user_ids or "").split(",") if s.strip()}
    default = next(iter(allowed)) if len(allowed) == 1 else ""
    owners = {"outlook": settings.outlook_owner_subject, "github_mcp": settings.github_mcp_owner_subject}
    return frozenset(service for service, explicit in owners.items()
                     if (owner := (explicit or "").strip() or default)
                     and owner != "*" and owner == auth.auth_subject)
