from __future__ import annotations

import time
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"
    INTERRUPTED = "interrupted"


class JobRecord(BaseModel):
    job_id: str
    tool_name: str
    status: JobStatus = JobStatus.QUEUED
    progress: int = 0  # 0 to 100
    message: str = "Queued"
    start_time: float = Field(default_factory=time.time)
    end_time: float | None = None
    output_paths: list[str] = Field(default_factory=list)
    error: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    pid: int | None = None
    created_at: str = Field(default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    updated_at: str = Field(default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))


class JobProgressEvent(BaseModel):
    event_id: int | str
    job_id: str
    percent: int
    message: str
    status: JobStatus
    timestamp: float = Field(default_factory=time.time)
    output_paths: list[str] = Field(default_factory=list)
    error: str | None = None
