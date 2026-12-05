"""Outbound dispatch adapter port with mock and SSRF-guarded webhook implementations."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol

import httpx

from app.core.config import Settings
from app.core.network import validate_outbound_url

OutboundOutcome = Literal["SENT", "UNKNOWN_EFFECT", "REJECTED", "UNAVAILABLE"]


@dataclass(frozen=True, slots=True)
class OutboundDispatchRequest:
    """Scoped, immutable request passed to an outbound quote dispatch adapter."""

    tenant_id: uuid.UUID
    correlation_id: str | None
    effect_id: uuid.UUID
    idempotency_key: str
    quote_id: uuid.UUID
    revision: int
    payload_hash: str
    effect_hash: str
    recipient_email: str
    channel: str
    subject: str
    body_text: str
    timeout_seconds: float


@dataclass(frozen=True, slots=True)
class OutboundProviderResult:
    """Typed provider outcome distinguishing confirmed send from ambiguous unknown effect."""

    outcome: OutboundOutcome
    provider_name: str
    provider_event_id: str | None
    recorded_at: datetime
    error_code: str | None = None
    error_detail: str | None = None


class OutboundDispatchPort(Protocol):
    """Contract for flag-gated outbound quotation dispatch executors."""

    def dispatch(self, request: OutboundDispatchRequest) -> OutboundProviderResult: ...


class MockOutboundDispatchAdapter:
    """Synthetic offline outbound dispatcher returning deterministic mock confirmations."""

    def __init__(self, *, forced_outcome: OutboundOutcome = "SENT") -> None:
        self.forced_outcome: OutboundOutcome = forced_outcome
        self.calls: list[OutboundDispatchRequest] = []

    def dispatch(self, request: OutboundDispatchRequest) -> OutboundProviderResult:
        self.calls.append(request)
        now = datetime.now(tz=UTC)
        if self.forced_outcome == "UNKNOWN_EFFECT":
            return OutboundProviderResult(
                outcome="UNKNOWN_EFFECT",
                provider_name="mock_smtp_dispatch",
                provider_event_id=None,
                recorded_at=now,
                error_code="TIMEOUT_UNKNOWN_EFFECT",
                error_detail="Simulated provider timeout after payload submission.",
            )
        if self.forced_outcome == "UNAVAILABLE":
            return OutboundProviderResult(
                outcome="UNAVAILABLE",
                provider_name="mock_smtp_dispatch",
                provider_event_id=None,
                recorded_at=now,
                error_code="UNAVAILABLE",
                error_detail="Simulated provider unavailability before acceptance.",
            )
        if self.forced_outcome == "REJECTED":
            return OutboundProviderResult(
                outcome="REJECTED",
                provider_name="mock_smtp_dispatch",
                provider_event_id=None,
                recorded_at=now,
                error_code="INVALID_PAYLOAD",
                error_detail="Simulated deterministic payload rejection.",
            )
        return OutboundProviderResult(
            outcome="SENT",
            provider_name="mock_smtp_dispatch",
            provider_event_id=f"mock-msg-{request.effect_id.hex[:16]}",
            recorded_at=now,
        )


class WebhookOutboundDispatchAdapter:
    """Allowlisted, HMAC-signed HTTP webhook outbound dispatcher (non-retrying on timeout)."""

    def __init__(self, settings: Settings, *, client: httpx.Client | None = None) -> None:
        if not settings.outbound_webhook_url:
            raise ValueError("outbound_webhook_url must be configured for webhook mode")
        allow_local = (
            settings.app_env in {"local", "test"} and settings.outbound_allow_insecure_local
        )
        self.url = validate_outbound_url(
            settings.outbound_webhook_url,
            allowed_hosts=settings.outbound_allowed_hosts or None,
            require_https=not allow_local,
            allow_private_ips=allow_local,
        )
        self.signing_secret = settings.webhook_signing_secret.get_secret_value().encode("utf-8")
        self.timeout_seconds = settings.outbound_timeout_seconds
        self._client = client

    def dispatch(self, request: OutboundDispatchRequest) -> OutboundProviderResult:
        now = datetime.now(tz=UTC)
        payload = {
            "effect_id": str(request.effect_id),
            "tenant_id": str(request.tenant_id),
            "quote_id": str(request.quote_id),
            "revision": request.revision,
            "payload_hash": request.payload_hash,
            "effect_hash": request.effect_hash,
            "recipient_email": request.recipient_email,
            "channel": request.channel,
            "subject": request.subject,
            "body_text": request.body_text,
        }
        raw_body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        sig = hmac.new(self.signing_secret, raw_body, hashlib.sha256).hexdigest()
        headers = {
            "Content-Type": "application/json",
            "Idempotency-Key": request.idempotency_key,
            "X-FreightOps-Signature": f"sha256={sig}",
            "X-Request-ID": request.correlation_id or str(request.effect_id),
        }

        owns_client = self._client is None
        client = self._client or httpx.Client(
            timeout=request.timeout_seconds or self.timeout_seconds,
            follow_redirects=False,
        )
        try:
            resp = client.post(self.url, content=raw_body, headers=headers)
        except httpx.TimeoutException:
            # Ambiguous outcome: never retry automatically; freeze effect for reconciliation.
            return OutboundProviderResult(
                outcome="UNKNOWN_EFFECT",
                provider_name="allowlisted_webhook_dispatch",
                provider_event_id=None,
                recorded_at=now,
                error_code="TIMEOUT_UNKNOWN_EFFECT",
                error_detail="Outbound provider request timed out; delivery state unknown.",
            )
        except httpx.RequestError as exc:
            return OutboundProviderResult(
                outcome="UNAVAILABLE",
                provider_name="allowlisted_webhook_dispatch",
                provider_event_id=None,
                recorded_at=now,
                error_code="UNAVAILABLE",
                error_detail=f"Transport failure prior to acceptance: {type(exc).__name__}",
            )
        finally:
            if owns_client:
                client.close()

        if 200 <= resp.status_code < 300:
            evt_id: str | None = None
            try:
                body_json = resp.json()
                if isinstance(body_json, dict) and body_json.get("provider_event_id"):
                    evt_id = str(body_json["provider_event_id"])[:160]
            except ValueError:
                evt_id = None
            return OutboundProviderResult(
                outcome="SENT",
                provider_name="allowlisted_webhook_dispatch",
                provider_event_id=evt_id or f"wh-{request.effect_id.hex[:16]}",
                recorded_at=now,
            )
        if 400 <= resp.status_code < 500:
            return OutboundProviderResult(
                outcome="REJECTED",
                provider_name="allowlisted_webhook_dispatch",
                provider_event_id=None,
                recorded_at=now,
                error_code="INVALID_PAYLOAD" if resp.status_code != 401 else "AUTH_REVOKED",
                error_detail=f"Provider rejected dispatch with HTTP {resp.status_code}.",
            )
        return OutboundProviderResult(
            outcome="UNKNOWN_EFFECT",
            provider_name="allowlisted_webhook_dispatch",
            provider_event_id=None,
            recorded_at=now,
            error_code="UNKNOWN_EFFECT_5XX",
            error_detail=f"Provider returned ambiguous HTTP {resp.status_code}.",
        )


def build_outbound_dispatcher(settings: Settings) -> OutboundDispatchPort:
    """Resolve configured outbound dispatcher port from Settings."""
    if settings.outbound_provider_mode == "webhook":
        return WebhookOutboundDispatchAdapter(settings)
    if settings.outbound_provider_mode == "mock" and settings.app_env in {"local", "test"}:
        return MockOutboundDispatchAdapter()
    raise RuntimeError(
        f"Outbound provider mode '{settings.outbound_provider_mode}' is unavailable in "
        f"environment '{settings.app_env}'"
    )
