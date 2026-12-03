"""Typed OIDC verifier port and verified identity model."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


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


class OIDCVerifierPort(Protocol):
    """Port implemented by OIDC adapters (mock in P0 local/test, real OIDC in staging/prod)."""

    def verify_bearer_token(self, token: str) -> VerifiedIdentity:
        """Validate bearer token signature, issuer, audience, and expiry."""
