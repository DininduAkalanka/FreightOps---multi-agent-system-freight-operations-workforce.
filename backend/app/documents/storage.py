"""Private quarantine object storage port and local emulator adapter (SEC-04, ADR-008)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class StoredBlobResult:
    object_key: str
    sha256: str
    size_bytes: int


class ObjectStoragePort(Protocol):
    """Port for private tenant-isolated object storage with signed short-lived access."""

    def put_object(self, *, tenant_id: uuid.UUID, data: bytes) -> StoredBlobResult:
        """Persist raw bytes under a random opaque object key."""

    def get_object(self, *, tenant_id: uuid.UUID, object_key: str) -> bytes:
        """Retrieve raw bytes after verifying tenant-scoped key boundary."""

    def issue_signed_token(
        self,
        *,
        tenant_id: uuid.UUID,
        object_id: uuid.UUID,
        purpose: str,
        ttl_seconds: int = 300,
    ) -> str:
        """Issue short-lived HMAC-signed access token (never logged)."""

    def verify_signed_token(
        self,
        token: str,
        *,
        expected_tenant_id: uuid.UUID,
        expected_object_id: uuid.UUID,
        expected_purpose: str,
    ) -> bool:
        """Verify signed token integrity, expiry, tenant, object, and purpose."""


class LocalQuarantineStorageAdapter:
    """Local filesystem quarantine storage emulator for synthetic dev/CI tests."""

    def __init__(self, *, base_dir: str | Path, signing_secret: str) -> None:
        self._base_dir = Path(base_dir).resolve()
        self._base_dir.mkdir(parents=True, exist_ok=True)
        self._secret = signing_secret.encode("utf-8")

    def _safe_resolve(self, tenant_id: uuid.UUID, object_key: str) -> Path:
        expected_prefix = f"{tenant_id}/"
        if not object_key.startswith(expected_prefix):
            raise PermissionError("Object key tenant prefix mismatch")
        candidate = (self._base_dir / object_key).resolve()
        if not candidate.is_relative_to(self._base_dir):
            raise PermissionError("Path traversal blocked")
        return candidate

    def put_object(self, *, tenant_id: uuid.UUID, data: bytes) -> StoredBlobResult:
        object_key = f"{tenant_id}/{uuid.uuid4().hex}"
        target = self._safe_resolve(tenant_id, object_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        return StoredBlobResult(object_key=object_key, sha256=digest, size_bytes=len(data))

    def get_object(self, *, tenant_id: uuid.UUID, object_key: str) -> bytes:
        target = self._safe_resolve(tenant_id, object_key)
        if not target.is_file():
            raise FileNotFoundError("Quarantined object not found")
        return target.read_bytes()

    def issue_signed_token(
        self,
        *,
        tenant_id: uuid.UUID,
        object_id: uuid.UUID,
        purpose: str,
        ttl_seconds: int = 300,
    ) -> str:
        payload = {
            "t": str(tenant_id),
            "o": str(object_id),
            "p": purpose,
            "exp": int(time.time()) + ttl_seconds,
        }
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
        sig = hmac.new(self._secret, b64.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{b64}.{sig}"

    def verify_signed_token(
        self,
        token: str,
        *,
        expected_tenant_id: uuid.UUID,
        expected_object_id: uuid.UUID,
        expected_purpose: str,
    ) -> bool:
        try:
            b64, sig = token.split(".", 1)
            expected_sig = hmac.new(
                self._secret, b64.encode("ascii"), hashlib.sha256
            ).hexdigest()
            if not hmac.compare_digest(sig, expected_sig):
                return False
            padded = b64 + "=" * (-len(b64) % 4)
            payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
            return (
                payload.get("t") == str(expected_tenant_id)
                and payload.get("o") == str(expected_object_id)
                and payload.get("p") == expected_purpose
                and int(payload.get("exp", 0)) > int(time.time())
            )
        except Exception:
            return False
