"""Standards-based OIDC JWT/JWKS verifier adapter (FR-01, SEC-01, ADR-010)."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

import httpx
import jwt
from fastapi import status
from jwt import InvalidTokenError, PyJWK

from app.auth.ports import VerifiedIdentity, parse_auth_time
from app.core.config import Settings
from app.core.errors import AppProblemError
from app.core.network import validate_outbound_url

_ALLOWED_ASYMMETRIC_ALGS = frozenset(
    {"RS256", "RS384", "RS512", "ES256", "ES384", "ES512", "PS256", "PS384", "PS512", "EdDSA"}
)
_MFA_AMR_VALUES = frozenset({"mfa", "otp", "totp", "hwk", "swk", "webauthn", "fido"})
logger = logging.getLogger(__name__)


class JWKS_OIDCAdapter:
    """Asymmetric JWT signature, claim, issuer, audience, and expiry verifier using OIDC JWKS."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.Client | None = None,
    ) -> None:
        if settings.oidc_mode != "oidc":
            raise RuntimeError("JWKS_OIDCAdapter requires oidc_mode='oidc'")
        if not settings.oidc_jwks_url:
            raise ValueError("oidc_jwks_url must be configured when oidc_mode='oidc'")

        algs = settings.oidc_allowed_algorithms
        bad_algs = [a for a in algs if a not in _ALLOWED_ASYMMETRIC_ALGS]
        if not algs or bad_algs:
            raise ValueError(
                f"OIDC allowed algorithms must be asymmetric only; rejected: {bad_algs or 'empty'}"
            )

        self._issuer = settings.oidc_issuer_url.rstrip("/")
        self._audience = settings.oidc_audience
        self._jwks_url = validate_outbound_url(
            settings.oidc_jwks_url,
            require_https=not settings.oidc_allow_insecure_local,
            allow_private_ips=settings.oidc_allow_insecure_local,
        )
        self._allowed_algs = tuple(settings.oidc_allowed_algorithms)
        self._cache_ttl = settings.oidc_jwks_cache_ttl_seconds
        self._client = http_client or httpx.Client(follow_redirects=False, timeout=5.0)
        self._lock = threading.Lock()
        self._keys_by_kid: dict[str, PyJWK] = {}
        self._fallback_keys: list[PyJWK] = []
        self._last_fetch_mono: float = 0.0
        self._last_forced_refresh_mono: float = 0.0

    def _refresh_jwks(self, *, force: bool = False) -> None:
        now = time.monotonic()
        with self._lock:
            if not force and self._keys_by_kid and (now - self._last_fetch_mono) < self._cache_ttl:
                return
            if force and (now - self._last_forced_refresh_mono) < 30.0 and self._keys_by_kid:
                return
            try:
                resp = self._client.get(self._jwks_url)
                resp.raise_for_status()
                body = resp.json()
                raw_keys = body.get("keys")
                if not isinstance(raw_keys, list) or not raw_keys:
                    raise ValueError("JWKS response missing non-empty keys list")
            except Exception as exc:
                raise AppProblemError(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    code="OIDC_JWKS_UNAVAILABLE",
                    title="OIDC identity keys unavailable",
                    detail="Unable to retrieve identity provider verification keys.",
                ) from exc

            by_kid: dict[str, PyJWK] = {}
            fallback: list[PyJWK] = []
            for entry in raw_keys:
                if not isinstance(entry, dict):
                    continue
                try:
                    jwk = PyJWK.from_dict(entry)
                except Exception as exc:
                    logger.debug("Skipping invalid JWKS entry: %s", type(exc).__name__)
                    continue
                kid = entry.get("kid")
                if isinstance(kid, str) and kid.strip():
                    by_kid[kid.strip()] = jwk
                else:
                    fallback.append(jwk)

            if not by_kid and not fallback:
                raise AppProblemError(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    code="OIDC_JWKS_UNAVAILABLE",
                    title="OIDC identity keys unavailable",
                    detail="Identity provider returned no valid verification keys.",
                )

            self._keys_by_kid = by_kid
            self._fallback_keys = fallback
            self._last_fetch_mono = now
            if force:
                self._last_forced_refresh_mono = now

    def _resolve_signing_key(self, token: str) -> PyJWK:
        try:
            header = jwt.get_unverified_header(token)
        except InvalidTokenError as exc:
            raise self._unauthorized("Malformed bearer token header.") from exc

        alg = header.get("alg")
        if not isinstance(alg, str) or alg not in self._allowed_algs:
            raise self._unauthorized("Unsupported JWT signing algorithm.")

        kid = header.get("kid")
        self._refresh_jwks(force=False)

        with self._lock:
            if isinstance(kid, str) and kid.strip():
                key = self._keys_by_kid.get(kid.strip())
                if key is not None:
                    return key
            elif len(self._fallback_keys) == 1:
                return self._fallback_keys[0]

        # Bounded single refresh on unseen key ID to support seamless IdP key rotation.
        self._refresh_jwks(force=True)
        with self._lock:
            if isinstance(kid, str) and kid.strip():
                key = self._keys_by_kid.get(kid.strip())
                if key is not None:
                    return key
            elif len(self._fallback_keys) == 1:
                return self._fallback_keys[0]

        raise self._unauthorized("Unknown or untrusted token key identifier.")

    def verify_bearer_token(self, token: str) -> VerifiedIdentity:
        """Verify asymmetric OIDC JWT signature, issuer, audience, expiry, and claims."""
        signing_key = self._resolve_signing_key(token)
        try:
            claims: dict[str, Any] = jwt.decode(
                token,
                signing_key.key,
                algorithms=list(self._allowed_algs),
                audience=self._audience,
                issuer=self._issuer,
                options={"require": ["exp", "iss", "aud", "sub"]},
                leeway=30,
            )
        except InvalidTokenError as exc:
            raise self._unauthorized("Bearer token verification failed.") from exc

        subject = str(claims.get("sub", "")).strip()
        email = str(claims.get("email", "")).strip().lower()
        display_name = str(claims.get("name", email)).strip() or email
        if not subject or not email:
            raise self._unauthorized("Required OIDC identity claims missing.")

        raw_amr = claims.get("amr") or []
        amr = tuple(
            str(item).lower() for item in raw_amr if isinstance(item, str) and item.strip()
        )
        mfa_verified = any(val in _MFA_AMR_VALUES for val in amr)
        token_tid = claims.get("tid")

        return VerifiedIdentity(
            issuer=self._issuer,
            subject=subject,
            email=email,
            display_name=display_name,
            mfa_verified=mfa_verified,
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
