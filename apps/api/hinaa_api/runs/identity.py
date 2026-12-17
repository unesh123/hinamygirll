import hashlib
from uuid import uuid4


def tool_run_id(owner, key=None):
    return "run_" + (
        hashlib.sha256(f"{owner}:{key}".encode()).hexdigest()[:24] if key else uuid4().hex[:24]
    )
