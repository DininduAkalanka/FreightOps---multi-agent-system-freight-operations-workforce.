"""Explicitly labeled Mock OIDC adapter for local/test synthetic environments ONLY."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from fastapi import status

from app.auth.ports import VerifiedIdentity, parse_auth_time
from app.core.config import Settings
from app.core.errors import AppProblemError


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64url_decode(encoded: str) -> bytes:
    padded = encoded + "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


class MockOIDCAdapter:
    """HMAC-SHA256 mock OIDC issuer/verifier (forbidden outside local/test)."""

    def __init__(self, settings: Settings) -> None:
        if settings.app_env not in {"local", "test"} or settings.oidc_mode != "mock":
            raise RuntimeError(
                "MockOIDCAdapter cannot be instantiated outside local/test mock mode"
            )
        self._issuer = settings.oidc_issuer_url
        self._audience = settings.oidc_audience
        self._signing_key = settings.secret_key.get_secret_value().encode("utf-8")
        self._default_ttl = settings.access_token_ttl_seconds

    def issue_mock_token(
        self,
        *,
        subject: str,
        email: str,
        display_name: str,
        mfa_verified: bool = True,
        ttl_seconds: int | None = None,
        issuer_override: str | None = None,
        audience_override: str | None = None,
        tenant_id: str | None = None,
        signed_in_seconds_ago: int | None = 0,
        email_verified: bool = True,
    ) -> str:
        """Issue a signed synthetic token for local development and automated testing."""
        now = int(time.time())
        ttl = self._default_ttl if ttl_seconds is None else ttl_seconds
        header = {"alg": "HS256", "typ": "JWT", "mock": True}
        amr = ["pwd", "mfa"] if mfa_verified else ["pwd"]
        payload: dict[str, Any] = {
            "iss": issuer_override or self._issuer,
            "aud": audience_override or self._audience,
            "sub": subject,
            "email": email,
            "email_verified": email_verified,
            "name": display_name,
            "amr": amr,
            "iat": now,
            "exp": now + ttl,
        }
        if signed_in_seconds_ago is not None:
            payload["auth_time"] = now - signed_in_seconds_ago
        if tenant_id is not None:
            payload["tid"] = tenant_id

        header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        payload_b64 = _b64url_encode(
            json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        )
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        sig = hmac.new(self._signing_key, signing_input, hashlib.sha256).digest()
        return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"

    def verify_bearer_token(self, token: str) -> VerifiedIdentity:
        """Verify mock JWT signature, issuer, audience, and expiry."""
        parts = token.split(".")
        if len(parts) != 3:
            raise self._unauthorized("Malformed bearer token.")

        header_b64, payload_b64, sig_b64 = parts
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(self._signing_key, signing_input, hashlib.sha256).digest()
        try:
            provided_sig = _b64url_decode(sig_b64)
            if not hmac.compare_digest(provided_sig, expected_sig):
                raise self._unauthorized("Token signature verification failed.")
            claims = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        except AppProblemError:
            raise
        except Exception as exc:
            raise self._unauthorized("Invalid token encoding.") from exc

        if claims.get("iss") != self._issuer:
            raise self._unauthorized("Untrusted token issuer.")
        if claims.get("aud") != self._audience:
            raise self._unauthorized("Invalid token audience.")

        exp = claims.get("exp")
        if not isinstance(exp, int) or exp <= int(time.time()):
            raise self._unauthorized("Session token has expired.")

        subject = str(claims.get("sub", "")).strip()
        email = str(claims.get("email", "")).strip().lower()
        display_name = str(claims.get("name", email)).strip() or email
        if not subject or not email:
            raise self._unauthorized("Required identity claims missing.")

        raw_amr = claims.get("amr") or []
        amr = tuple(str(item) for item in raw_amr if isinstance(item, str))
        token_tid = claims.get("tid")

        return VerifiedIdentity(
            issuer=self._issuer,
            subject=subject,
            email=email,
            display_name=display_name,
            mfa_verified="mfa" in amr,
            amr=amr,
            token_tenant_id=str(token_tid) if token_tid else None,
            authenticated_at=parse_auth_time(claims),
            email_verified=claims.get("email_verified") is True,
        )

    @staticmethod
    def _unauthorized(detail: str) -> AppProblemError:
        return AppProblemError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="UNAUTHENTICATED",
            title="Authentication required",
            detail=detail,
        )
