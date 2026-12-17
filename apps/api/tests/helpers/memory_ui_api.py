"""Offline model with real API and persistence, for browser verification only."""
import os
from hinaa_api.main import app
from hinaa_api.agency import get_agency_runtime
from hinaa_api.intelligence.heartbeat import heartbeat_daemon
get_agency_runtime().start=lambda:None
heartbeat_daemon.start=lambda:None
import uvicorn
uvicorn.run(app,host="127.0.0.1",port=int(os.environ.get("HINAA_UI_TEST_PORT","8017")),
            log_level="warning",access_log=False)
