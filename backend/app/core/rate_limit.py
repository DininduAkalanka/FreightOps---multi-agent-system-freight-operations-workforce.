"""SEC-12 API request rate limiting (token bucket, RFC 9457 ``429`` + ``Retry-After``).

Design notes
------------
* In-process token buckets keyed by ``scope`` and caller identity. Authenticated callers are
  keyed by a SHA-256 digest of the bearer token (the raw token is never stored or logged);
  anonymous callers are keyed by client IP. ``X-Forwarded-For`` is honoured only for an
  explicitly configured number of trusted proxy hops, so clients cannot spoof their identity.
* Two scopes: ``default`` for general API traffic and ``strict`` for credential issuance and
  privacy-sensitive mutations. Liveness/readiness, the metrics scrape and CORS preflight are
  exempt so that health checks and monitoring keep working under load.
* Limits are per API process. Multi-replica deployments must combine this with edge request
  limits (load balancer / WAF) or a shared store; see ``docs/api-and-pricing-spec.md``.
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.errors import ProblemDetail
from app.core.telemetry import telemetry_registry

if TYPE_CHECKING:
    from app.core.config import Settings

RateLimitScope = Literal["default", "strict"]

logger = logging.getLogger("freightops.ratelimit")

_EXEMPT_PATHS: frozenset[str] = frozenset(
    {"/healthz", "/health/live", "/readyz", "/health/ready", "/metrics/prometheus"}
)
_STRICT_POST_PREFIXES: tuple[str, ...] = (
    "/api/v1/auth/",
    "/api/v1/exports",
    "/api/v1/deletion-requests",
    "/api/v1/privacy/",
)


@dataclass(frozen=True)
class RateLimitDecision:
    """Outcome of a single rate-limit check."""

    allowed: bool
    limit: int
    remaining: int
    retry_after_seconds: int


@dataclass
class _Bucket:
    tokens: float
    updated: float


class TokenBucketRateLimiter:
    """Thread-safe, memory-bounded token-bucket limiter (LRU eviction of idle callers)."""

    def __init__(
        self,
        *,
        max_tracked_keys: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_tracked_keys < 1:
            raise ValueError("max_tracked_keys must be >= 1")
        self._max_keys = max_tracked_keys
        self._clock = clock
        self._lock = threading.Lock()
        self._buckets: OrderedDict[str, _Bucket] = OrderedDict()

    @property
    def tracked_keys(self) -> int:
        with self._lock:
            return len(self._buckets)

    def check(self, key: str, *, limit_per_minute: int) -> RateLimitDecision:
        """Consume one token for ``key``; deny with a whole-second retry hint when empty."""
        if limit_per_minute < 1:
            raise ValueError("limit_per_minute must be >= 1")
        capacity = float(limit_per_minute)
        refill_per_second = capacity / 60.0
        now = self._clock()

        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = _Bucket(tokens=capacity, updated=now)
                self._buckets[key] = bucket
                while len(self._buckets) > self._max_keys:
                    self._buckets.popitem(last=False)
            else:
                elapsed = max(0.0, now - bucket.updated)
                bucket.tokens = min(capacity, bucket.tokens + elapsed * refill_per_second)
                bucket.updated = now
                self._buckets.move_to_end(key)

            if bucket.tokens >= 1.0:
                bucket.tokens -= 1.0
                return RateLimitDecision(
                    allowed=True,
                    limit=limit_per_minute,
                    remaining=int(bucket.tokens),
                    retry_after_seconds=0,
                )

            deficit = 1.0 - bucket.tokens
            retry_after = max(1, math.ceil(deficit / refill_per_second))
            return RateLimitDecision(
                allowed=False,
                limit=limit_per_minute,
                remaining=0,
                retry_after_seconds=retry_after,
            )


def classify_scope(method: str, path: str) -> RateLimitScope | None:
    """Return the rate-limit scope for a request, or ``None`` when the request is exempt."""
    upper = method.upper()
    if upper == "OPTIONS" or path in _EXEMPT_PATHS:
        return None
    if upper == "POST" and path.startswith(_STRICT_POST_PREFIXES):
        return "strict"
    return "default"


def resolve_client_ip(
    *,
    peer_host: str | None,
    forwarded_for: str | None,
    trusted_proxy_hops: int,
) -> str:
    """Resolve the caller IP, trusting ``X-Forwarded-For`` only for configured proxy hops."""
    if trusted_proxy_hops > 0 and forwarded_for:
        hops = [part.strip() for part in forwarded_for.split(",") if part.strip()]
        if len(hops) >= trusted_proxy_hops:
            candidate = hops[-trusted_proxy_hops]
            try:
                return str(ipaddress.ip_address(candidate))
            except ValueError:
                pass
    return peer_host or "unknown"


def caller_identity_from_scope(scope: Scope, *, trusted_proxy_hops: int) -> str:
    """Derive a non-reversible caller key from an ASGI scope: token digest, else client IP."""
    headers = Headers(scope=scope)
    authorization = headers.get("authorization", "")
    scheme, _, credentials = authorization.partition(" ")
    if scheme.lower() == "bearer" and credentials.strip():
        digest = hashlib.sha256(credentials.strip().encode("utf-8")).hexdigest()[:32]
        return f"tok:{digest}"
    client = scope.get("client")
    peer = client[0] if client else None
    ip = resolve_client_ip(
        peer_host=peer,
        forwarded_for=headers.get("x-forwarded-for"),
        trusted_proxy_hops=trusted_proxy_hops,
    )
    return f"ip:{ip}"


def caller_identity(request: Request, *, trusted_proxy_hops: int) -> str:
    """Derive a non-reversible caller key for a Starlette request."""
    return caller_identity_from_scope(request.scope, trusted_proxy_hops=trusted_proxy_hops)


class RateLimitMiddleware:
    """Pure ASGI middleware enforcing SEC-12 limits (avoids BaseHTTPMiddleware overhead)."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        settings: Settings,
        limiter: TokenBucketRateLimiter,
    ) -> None:
        self.app = app
        self.limiter = limiter
        self.trusted_proxy_hops = settings.rate_limit_trusted_proxy_hops
        self.limits: dict[RateLimitScope, int] = {
            "default": settings.rate_limit_default_per_minute,
            "strict": settings.rate_limit_strict_per_minute,
        }

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "GET"))
        path = str(scope.get("path", ""))
        limit_scope = classify_scope(method, path)
        if limit_scope is None:
            await self.app(scope, receive, send)
            return

        identity = caller_identity_from_scope(scope, trusted_proxy_hops=self.trusted_proxy_hops)
        decision = self.limiter.check(
            f"{limit_scope}:{identity}", limit_per_minute=self.limits[limit_scope]
        )
        if decision.allowed:
            await self.app(scope, receive, send)
            return

        telemetry_registry.record_rate_limited(scope=limit_scope)
        logger.warning(
            "rate_limited scope=%s method=%s path=%s",
            limit_scope,
            method,
            path,
            extra={"event_code": "RATE_LIMITED"},
        )
        state = scope.get("state") or {}
        problem = ProblemDetail(
            type="https://freightops.invalid/problems/rate_limited",
            title="Too many requests",
            status=429,
            code="RATE_LIMITED",
            detail=(
                f"Request rate limit of {decision.limit} per minute exceeded. "
                f"Retry after {decision.retry_after_seconds} seconds."
            ),
            trace_id=str(state.get("trace_id", "unknown-trace")),
        )
        response = JSONResponse(
            status_code=429,
            content=problem.model_dump(),
            media_type="application/problem+json",
            headers={"Retry-After": str(decision.retry_after_seconds)},
        )
        await response(scope, receive, send)
