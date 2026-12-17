"""Subprocess-only real API harness for forced-kill recovery tests."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
target = Path(os.environ["KILL_TEST_TARGET"]).resolve()
counter = Path(os.environ["KILL_TEST_COUNTER"]).resolve()


def audit(event, args):
    if event != "open" or not isinstance(args[0], (str, bytes, os.PathLike)):
        return
    try:
        path = Path(os.fsdecode(args[0])).resolve()
    except TypeError, ValueError:
        return
    mode = args[1]
    if path == target and isinstance(mode, str) and ("w" in mode or "a" in mode or "+" in mode):
        fd = os.open(counter, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
        try:
            os.write(fd, b"write\n")
        finally:
            os.close(fd)


sys.addaudithook(audit)
import uvicorn
from hinaa_api.main import app

uvicorn.run(
    app,
    host="127.0.0.1",
    port=int(os.environ["KILL_TEST_PORT"]),
    log_level="warning",
    access_log=False,
)
