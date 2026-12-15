"""SEC-12 / SEC-06: request bodies are bounded before authentication and parsing."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from itertools import chain
from pathlib import Path

import pytest
from app.core.body_limit import (
    MAX_ATTACHMENT_BASE64_CHARS,
    MULTIPART_OVERHEAD_BYTES,
    BodySizeLimitMiddleware,
    body_limit_for,
)
from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.engine import Engine
from starlette.types import Message, Receive, Scope, Send

_MIB = 1024 * 1024
_LIMIT = 3 * _MIB
_DOCUMENT = "/api/v1/documents/6f1c1f0e-0000-4000-8000-000000000001/complete"
_WEBHOOK = "/api/v1/webhooks/email/mock_forwarding"
_FILE_PART_START = (
    b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.pdf"\r\n'
    b"Content-Type: application/pdf\r\n\r\n"
)


def _settings(tmp_path: Path, **overrides: object) -> Settings:
    base: dict[str, object] = {
        "app_env": "test",
        "oidc_mode": "mock",
        "model_gateway_mode": "mock",
        "quarantine_storage_dir": str(tmp_path),
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


@pytest.fixture
def api(tmp_path: Path, sqlite_engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app(_settings(tmp_path), engine=sqlite_engine)) as client:
        yield client


def _chunks(total: int) -> Iterator[bytes]:
    """Yield a body without a known length, so no Content-Length header is sent."""
    while total > 0:
        size = min(total, 256 * 1024)
        yield b" " * size
        total -= size


@pytest.mark.parametrize(
    ("method", "path", "expected"),
    [
        ("POST", "/api/v1/rate-imports", _LIMIT),
        ("POST", _DOCUMENT, 20 * _MIB + MULTIPART_OVERHEAD_BYTES),
        ("POST", _WEBHOOK, _LIMIT + 10 * MAX_ATTACHMENT_BASE64_CHARS),
        # Only the exact action gets the larger allowance.
        ("PUT", _DOCUMENT, _LIMIT),
        ("POST", f"{_DOCUMENT}/extra", _LIMIT),
        ("POST", "/api/v1/documents", _LIMIT),
        ("POST", f"{_WEBHOOK}/extra", _LIMIT),
    ],
)
def test_limit_depends_on_the_action(
    tmp_path: Path, method: str, path: str, expected: int
) -> None:
    assert body_limit_for(method, path, _settings(tmp_path)) == expected


def test_oversized_json_is_refused_before_sign_in_with_problem_details(api: TestClient) -> None:
    response = api.post(
        "/api/v1/inquiries",
        content=b" " * (_LIMIT + 1),
        headers={
            "Content-Type": "application/json",
            "Origin": "http://localhost:3000",
            "X-Request-ID": "trace-body-limit",
        },
    )
    assert response.status_code == 413
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "PAYLOAD_TOO_LARGE"
    assert response.json()["trace_id"] == "trace-body-limit"
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("content_type", ["application/json", "multipart/form-data; boundary=x"])
def test_oversized_body_without_a_declared_length_is_refused(
    api: TestClient, content_type: str
) -> None:
    response = api.post(
        "/api/v1/inquiries",
        content=_chunks(_LIMIT + 1),
        headers={"Content-Type": content_type},
    )
    assert response.status_code == 413
    assert response.json()["code"] == "PAYLOAD_TOO_LARGE"


def test_body_at_the_limit_still_reaches_the_normal_checks(api: TestClient) -> None:
    for content in (b" " * _LIMIT, _chunks(_LIMIT)):
        response = api.post(
            "/api/v1/inquiries", content=content, headers={"Content-Type": "application/json"}
        )
        assert response.status_code in {401, 422}


def test_signed_email_webhook_and_uploads_keep_their_larger_allowance(api: TestClient) -> None:
    body = b" " * (_LIMIT + 1)
    webhook = api.post(_WEBHOOK, content=body)
    assert webhook.status_code == 401

    upload = api.post(
        _DOCUMENT,
        files={"file": ("a.pdf", body, "application/pdf")},
        headers={"X-Upload-Token": "synthetic"},
    )
    assert upload.status_code == 401


def test_oversized_upload_and_webhook_streams_are_refused(
    tmp_path: Path, sqlite_engine: Engine
) -> None:
    settings = _settings(tmp_path, max_upload_bytes=1024, max_email_attachments=1)
    with TestClient(create_app(settings, engine=sqlite_engine)) as client:
        for path, start, content_type in (
            (_DOCUMENT, _FILE_PART_START, "multipart/form-data; boundary=x"),
            (_WEBHOOK, b"", "application/json"),
        ):
            limit = body_limit_for("POST", path, settings)
            response = client.post(
                path,
                content=chain([start], _chunks(limit + 1)),
                headers={"Content-Type": content_type},
            )
            assert response.status_code == 413, path
            assert response.json()["code"] == "PAYLOAD_TOO_LARGE"


def test_reading_stops_as_soon_as_the_limit_is_passed(tmp_path: Path) -> None:
    reads = 0
    sent: list[Message] = []

    async def receive() -> Message:
        nonlocal reads
        reads += 1
        return {"type": "http.request", "body": b"x" * _MIB, "more_body": True}

    async def send(message: Message) -> None:
        sent.append(message)

    async def endless_reader(scope: Scope, receive: Receive, send: Send) -> None:
        while True:
            await receive()

    middleware = BodySizeLimitMiddleware(endless_reader, settings=_settings(tmp_path))
    scope: Scope = {"type": "http", "method": "POST", "path": "/api/v1/x", "headers": []}
    asyncio.run(middleware(scope, receive, send))

    assert reads == 4
    assert sent[0]["status"] == 413


def test_limit_configuration_is_bounded(tmp_path: Path) -> None:
    for value in (0, 11 * _MIB):
        with pytest.raises(ValidationError):
            _settings(tmp_path, max_request_body_bytes=value)
