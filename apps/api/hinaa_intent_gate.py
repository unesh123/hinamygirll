"""Backward-compatibility shim.

The intent gate now lives inside the package at ``hinaa_api.intent_gate_regex``
so it ships with the Docker image (which copies only ``hinaa_api/``). This
module aliases itself to the packaged module so ``import hinaa_intent_gate``
keeps working for old scripts and returns the very same module object.
"""

from __future__ import annotations

import sys

from hinaa_api import intent_gate_regex as _impl

sys.modules[__name__] = _impl
