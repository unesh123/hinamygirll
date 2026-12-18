"""Authenticated memory capability supplied by AgentRuntime, never by model arguments."""

from contextvars import ContextVar

active_memory = ContextVar("active_memory", default=None)
