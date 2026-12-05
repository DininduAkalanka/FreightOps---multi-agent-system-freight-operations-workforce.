"""P1 native mailbox OAuth connector port with encrypted token support (FR-24, TC-23)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol

from app.core.config import Settings

MailProvider = Literal["gmail", "ms_graph"]

ALLOWED_MAIL_SCOPES: dict[str, frozenset[str]] = {
    "gmail": frozenset({"https://www.googleapis.com/auth/gmail.readonly"}),
    "ms_graph": frozenset({"Mail.Read", "offline_access"}),
}


@dataclass(frozen=True, slots=True)
class OAuthTokenExchangeResult:
    """Result of exchanging an OAuth authorization code for a scoped mailbox token."""

    provider: str
    account_binding: str
    granted_scopes: tuple[str, ...]
    access_token: str
    refresh_token: str


@dataclass(frozen=True, slots=True)
class FetchedNativeEmail:
    """Normalized read-only message fetched from an authorized OAuth mailbox."""

    provider_event_id: str
    message_id: str
    received_at: datetime
    sender: str
    recipient: str
    subject: str
    body_text: str


@dataclass(frozen=True, slots=True)
class NativeMailFetchResult:
    """Typed mailbox fetch outcome distinguishing auth revocation from clean messages."""

    outcome: Literal["OK", "AUTH_REVOKED", "UNAVAILABLE"]
    fetched_at: datetime
    messages: tuple[FetchedNativeEmail, ...] = ()
    error_detail: str | None = None


class NativeMailPort(Protocol):
    """Contract for least-privilege native OAuth mailbox connectors."""

    def exchange_code(
        self,
        *,
        provider: str,
        code: str,
        account_binding: str,
        scopes: tuple[str, ...],
    ) -> OAuthTokenExchangeResult: ...

    def fetch_messages(
        self,
        *,
        tenant_id: uuid.UUID,
        provider: str,
        account_binding: str,
        access_token: str,
    ) -> NativeMailFetchResult: ...

    def revoke_token(self, *, provider: str, refresh_token: str) -> None: ...


class MockNativeMailAdapter:
    """Synthetic mock OAuth mailbox adapter with controllable revocation/failure simulation."""

    def __init__(self) -> None:
        self.revoked_tokens: set[str] = set()
        self.forced_fetch_outcome: Literal["OK", "AUTH_REVOKED", "UNAVAILABLE"] = "OK"
        self.fetch_calls: int = 0
        self.synthetic_messages: list[FetchedNativeEmail] = []

    def exchange_code(
        self,
        *,
        provider: str,
        code: str,
        account_binding: str,
        scopes: tuple[str, ...],
    ) -> OAuthTokenExchangeResult:
        token_suffix = f"{provider}-{account_binding}-{code}"
        return OAuthTokenExchangeResult(
            provider=provider,
            account_binding=account_binding,
            granted_scopes=scopes,
            access_token=f"mock-access-{token_suffix}",
            refresh_token=f"mock-refresh-{token_suffix}",
        )

    def fetch_messages(
        self,
        *,
        tenant_id: uuid.UUID,
        provider: str,
        account_binding: str,
        access_token: str,
    ) -> NativeMailFetchResult:
        _ = tenant_id
        self.fetch_calls += 1
        now = datetime.now(tz=UTC)
        if self.forced_fetch_outcome == "AUTH_REVOKED" or access_token in self.revoked_tokens:
            return NativeMailFetchResult(
                outcome="AUTH_REVOKED",
                fetched_at=now,
                error_detail="OAuth refresh/access token revoked by identity provider.",
            )
        if self.forced_fetch_outcome == "UNAVAILABLE":
            return NativeMailFetchResult(
                outcome="UNAVAILABLE",
                fetched_at=now,
                error_detail="Mailbox provider temporarily unavailable.",
            )
        if self.synthetic_messages:
            return NativeMailFetchResult(
                outcome="OK",
                fetched_at=now,
                messages=tuple(self.synthetic_messages),
            )
        return NativeMailFetchResult(
            outcome="OK",
            fetched_at=now,
            messages=(
                FetchedNativeEmail(
                    provider_event_id=f"oauth-evt-{account_binding}-001",
                    message_id=f"<oauth-{account_binding}-001@shipper.example.invalid>",
                    received_at=now,
                    sender="shipper-oauth@client.example.invalid",
                    recipient=f"{account_binding}@ops.example.invalid",
                    subject=f"OAuth Sync RFQ ({provider}) FRA -> ORD 420 kg",
                    body_text=(
                        "Please quote air freight from FRA to ORD, 420 kg gross weight, "
                        "2.0 cbm medical diagnostics cargo."
                    ),
                ),
            ),
        )

    def revoke_token(self, *, provider: str, refresh_token: str) -> None:
        _ = provider
        self.revoked_tokens.add(refresh_token)


def build_native_mail_adapter(settings: Settings) -> NativeMailPort:
    """Resolve configured native mail OAuth adapter."""
    if settings.native_mail_provider_mode == "mock" and settings.app_env in {"local", "test"}:
        return MockNativeMailAdapter()
    raise RuntimeError(
        f"Native mail provider mode '{settings.native_mail_provider_mode}' requires "
        "approved external OAuth credentials in staging/production"
    )
