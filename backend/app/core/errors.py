"""RFC 9457 Problem Details error model and FastAPI exception handlers."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException


class FieldErrorDetail(BaseModel):
    """Structured field-level validation error without exposing internal paths."""

    field: str
    reason: str


class ProblemDetail(BaseModel):
    """RFC 9457 compliant error payload per docs/03-architecture/api-contract.md."""

    type: str
    title: str
    status: int
    code: str
    detail: str
    trace_id: str
    errors: list[FieldErrorDetail] = Field(default_factory=list)


class AppProblemError(Exception):
    """Domain or policy exception rendered as an RFC 9457 JSON response."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        title: str,
        detail: str,
        problem_type: str | None = None,
        errors: list[FieldErrorDetail] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.code = code
        self.title = title
        self.detail = detail
        self.problem_type = problem_type or f"https://freightops.invalid/problems/{code.lower()}"
        self.errors = errors or []


def _trace_id_from_request(request: Request) -> str:
    return str(getattr(request.state, "trace_id", "unknown-trace"))


def _problem_response(problem: ProblemDetail) -> JSONResponse:
    return JSONResponse(
        status_code=problem.status,
        content=problem.model_dump(),
        media_type="application/problem+json",
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register global RFC 9457 exception handlers on the FastAPI app."""

    @app.exception_handler(AppProblemError)
    async def handle_app_problem(request: Request, exc: AppProblemError) -> JSONResponse:
        return _problem_response(
            ProblemDetail(
                type=exc.problem_type,
                title=exc.title,
                status=exc.status_code,
                code=exc.code,
                detail=exc.detail,
                trace_id=_trace_id_from_request(request),
                errors=exc.errors,
            )
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        field_errors = [
            FieldErrorDetail(
                field=".".join(str(part) for part in err.get("loc", ("body",))),
                reason=str(err.get("msg", "invalid input")),
            )
            for err in exc.errors()
        ]
        return _problem_response(
            ProblemDetail(
                type="https://freightops.invalid/problems/validation_error",
                title="Request validation failed",
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
                code="VALIDATION_ERROR",
                detail="One or more request fields failed schema validation.",
                trace_id=_trace_id_from_request(request),
                errors=field_errors,
            )
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        return _problem_response(
            ProblemDetail(
                type=f"https://freightops.invalid/problems/http_{exc.status_code}",
                title="HTTP error",
                status=exc.status_code,
                code=f"HTTP_{exc.status_code}",
                detail=str(exc.detail) if exc.detail else "Request failed.",
                trace_id=_trace_id_from_request(request),
            )
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, _exc: Exception) -> JSONResponse:
        # Never expose internal stack traces, paths, prompts, or credentials to callers.
        return _problem_response(
            ProblemDetail(
                type="https://freightops.invalid/problems/internal_error",
                title="Internal server error",
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                code="INTERNAL_ERROR",
                detail="An unexpected server error occurred. Provide trace_id when reporting.",
                trace_id=_trace_id_from_request(request),
            )
        )


def redact_dict(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow copy with sensitive keys redacted for safe logging."""
    sensitive_tokens = ("secret", "token", "password", "authorization", "key", "signed_url")
    redacted: dict[str, Any] = {}
    for k, v in payload.items():
        if any(tok in k.lower() for tok in sensitive_tokens):
            redacted[k] = "[REDACTED]"
        else:
            redacted[k] = v
    return redacted
