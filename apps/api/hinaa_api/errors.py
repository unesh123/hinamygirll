from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict


class ErrorBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    retryable: bool
    userActionRequired: bool
    correlationId: str


@dataclass(slots=True)
class HinaaError(Exception):
    code: str
    message: str
    status_code: int = 500
    retryable: bool = False
    user_action_required: bool = False
    # Operator-only diagnosis (raw provider text/exception). Deliberately absent
    # from ErrorBody so it never reaches a client response.
    developer_message: str | None = None
    upstream_status: int | None = None


async def hinaa_error_handler(request: Request, error: HinaaError) -> JSONResponse:
    body = ErrorBody(
        code=error.code,
        message=error.message,
        retryable=error.retryable,
        userActionRequired=error.user_action_required,
        correlationId=request.state.correlation_id,
    )
    return JSONResponse(
        status_code=error.status_code,
        content=body.model_dump(),
        media_type="application/problem+json",
        headers={"X-Correlation-ID": request.state.correlation_id},
    )


async def unhandled_error_handler(request: Request, _error: Exception) -> JSONResponse:
    body = ErrorBody(
        code="INTERNAL_ERROR",
        message="The request failed safely. Retry or check the server configuration.",
        retryable=True,
        userActionRequired=False,
        correlationId=request.state.correlation_id,
    )
    return JSONResponse(
        status_code=500,
        content=body.model_dump(),
        media_type="application/problem+json",
        headers={"X-Correlation-ID": request.state.correlation_id},
    )


def safe_error_text(value: Any, secrets: list[str]) -> str:
    text = str(value)
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[REDACTED]")
    return text[:500]
