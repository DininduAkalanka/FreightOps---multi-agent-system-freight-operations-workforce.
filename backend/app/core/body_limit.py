"""SEC-12 request body size limits (RFC 9457 ``413``).

The framework reads a request body before it checks who is calling, so this limit must sit
in front of authentication. A declared ``Content-Length`` over the limit is refused without
reading the body; bytes are also counted as they arrive, because the header may be missing
(chunked requests). The limit is chosen from the method and path, never from the
``Content-Type`` header, which the caller controls.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

from fastapi import status
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import ProblemDetail

if TYPE_CHECKING:
    from app.core.config import Settings

logger = logging.getLogger("freightops.bodylimit")

MAX_ATTACHMENT_BASE64_CHARS = 30 * 1024 * 1024
"""Longest encoded attachment the signed email webhook accepts."""

MULTIPART_OVERHEAD_BYTES = 64 * 1024
"""Room for multipart boundaries and part headers around one uploaded file."""

_UPLOAD_PATH = re.compile(r"/api/v1/documents/[^/]+/complete")
_EMAIL_WEBHOOK_PATH = re.compile(r"/api/v1/webhooks/email/[^/]+")


class _BodyTooLargeError(Exception):
    """Stops the application from reading any more of an oversized body."""


def body_limit_for(method: str, path: str, settings: Settings) -> int:
    """Return the largest body, in bytes, accepted for this request."""
    if method.upper() == "POST":
        if _UPLOAD_PATH.fullmatch(path):
            return settings.max_upload_bytes + MULTIPART_OVERHEAD_BYTES
        if _EMAIL_WEBHOOK_PATH.fullmatch(path):
            attachments = settings.max_email_attachments * MAX_ATTACHMENT_BASE64_CHARS
            return settings.max_request_body_bytes + attachments
    return settings.max_request_body_bytes


class BodySizeLimitMiddleware:
    """Pure ASGI middleware that refuses request bodies over the limit for their route."""

    def __init__(self, app: ASGIApp, *, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = body_limit_for(str(scope["method"]), str(scope["path"]), self.settings)
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdecimal() and int(declared) > limit:
            await self._refuse(limit, scope, receive, send)
            return

        received = 0
        too_large = False
        response_started = False

        async def counted_receive() -> Message:
            nonlocal received, too_large
            if too_large:
                raise _BodyTooLargeError
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    too_large = True
                    raise _BodyTooLargeError
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal response_started
            # The framework may turn the interrupted read into its own 400; drop that reply.
            if too_large and not response_started:
                return
            response_started = True
            await send(message)

        try:
            await self.app(scope, counted_receive, guarded_send)
        except Exception:
            if not too_large or response_started:
                raise
        if too_large and not response_started:
            await self._refuse(limit, scope, receive, send)

    async def _refuse(self, limit: int, scope: Scope, receive: Receive, send: Send) -> None:
        logger.warning(
            "request_body_too_large method=%s path=%s limit=%s",
            scope["method"],
            scope["path"],
            limit,
            extra={"event_code": "REQUEST_BODY_TOO_LARGE"},
        )
        state = scope.get("state") or {}
        problem = ProblemDetail(
            type="https://freightops.invalid/problems/payload_too_large",
            title="Request too large",
            status=status.HTTP_413_CONTENT_TOO_LARGE,
            code="PAYLOAD_TOO_LARGE",
            detail=f"The request is larger than the limit of {limit} bytes for this action.",
            trace_id=str(state.get("trace_id", "unknown-trace")),
        )
        response = JSONResponse(
            status_code=problem.status,
            content=problem.model_dump(),
            media_type="application/problem+json",
        )
        await response(scope, receive, send)
