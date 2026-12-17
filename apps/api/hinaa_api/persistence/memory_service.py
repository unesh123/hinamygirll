"""Compatibility import; personal memory is implemented under memory/."""
from ..memory.durable import *  # noqa: F401,F403
from ..memory.durable import _hash, _normalize, _uuid
from ..memory.system import MemorySystem as MemoryService
