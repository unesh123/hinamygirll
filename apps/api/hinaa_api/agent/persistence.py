"""Compatibility import; critical agent state is persisted by runs/. """
from ..runs.agent_state import AgentPersistenceService

__all__ = ["AgentPersistenceService"]
