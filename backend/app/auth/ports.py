"""Typed OIDC verifier port and verified identity model."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class VerifiedIdentity:
    """Server-verified OIDC identity claims."""

    issuer: str
    subject: str
    email: str
    display_name: str
    mfa_verified: bool
    amr: tuple[str, ...]
    token_tenant_id: str | None = None
    # When the person last actively signed in (OIDC `auth_time`); None when not stated.
    authenticated_at: int | None = None
    # True only when the identity provider states that it verified the email address.
    email_verified: bool = False


def parse_auth_time(claims: dict[str, Any]) -> int | None:
    """Read the OIDC `auth_time` claim. `iat` is not a substitute: silent refresh renews it."""
    value = claims.get("auth_time")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


class OIDCVerifierPort(Protocol):
    """Port implemented by OIDC adapters (mock in P0 local/test, real OIDC in staging/prod)."""

    def verify_bearer_token(self, token: str) -> VerifiedIdentity:
        """Validate bearer token signature, issuer, audience, and expiry."""
