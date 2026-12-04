"""Private quarantine storage port, local emulator, and S3 SigV4 adapter (SEC-04)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import quote, urlparse

import httpx

from app.core.config import Settings
from app.core.network import validate_outbound_url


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


def _validate_tenant_object_key(tenant_id: uuid.UUID, object_key: str) -> str:
    expected_prefix = f"{tenant_id}/"
    if not object_key.startswith(expected_prefix) or ".." in object_key.split("/"):
        raise PermissionError("Object key tenant prefix or path boundary violation")
    return object_key


class _SignedUploadTokenSupport:
    """Shared short-lived HMAC upload/access token generation and verification."""

    def __init__(self, *, signing_secret: str) -> None:
        self._secret = signing_secret.encode("utf-8")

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


class LocalQuarantineStorageAdapter(_SignedUploadTokenSupport):
    """Local filesystem quarantine storage emulator for synthetic dev/CI tests."""

    def __init__(self, *, base_dir: str | Path, signing_secret: str) -> None:
        super().__init__(signing_secret=signing_secret)
        self._base_dir = Path(base_dir).resolve()
        self._base_dir.mkdir(parents=True, exist_ok=True)

    def _safe_resolve(self, tenant_id: uuid.UUID, object_key: str) -> Path:
        _validate_tenant_object_key(tenant_id, object_key)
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


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


class S3QuarantineStorageAdapter(_SignedUploadTokenSupport):
    """S3-compatible private quarantine bucket adapter using AWS SigV4 (MinIO & AWS S3)."""

    def __init__(
        self,
        *,
        endpoint_url: str,
        bucket_name: str,
        access_key: str,
        secret_key: str,
        signing_secret: str,
        region: str = "us-east-1",
        use_path_style: bool = True,
        require_https: bool = True,
        allow_private_ips: bool = False,
        http_client: httpx.Client | None = None,
    ) -> None:
        super().__init__(signing_secret=signing_secret)
        cleaned_endpoint = validate_outbound_url(
            endpoint_url,
            require_https=require_https,
            allow_private_ips=allow_private_ips,
        ).rstrip("/")
        self._endpoint_url = cleaned_endpoint
        self._bucket = bucket_name.strip()
        if not self._bucket:
            raise ValueError("S3 bucket_name must be non-empty")
        self._access_key = access_key.strip()
        self._secret_key = secret_key.strip()
        if not self._access_key or not self._secret_key:
            raise ValueError("S3 credentials must be configured")
        self._region = region.strip() or "us-east-1"
        self._use_path_style = use_path_style
        self._client = http_client or httpx.Client(follow_redirects=False, timeout=15.0)

    def _build_target(self, object_key: str | None = None) -> tuple[str, str, str]:
        parsed = urlparse(self._endpoint_url)
        key_part = f"/{quote(object_key, safe='/')}" if object_key else ""
        if self._use_path_style:
            base_path = parsed.path.rstrip("/")
            canonical_uri = f"{base_path}/{quote(self._bucket, safe='')}{key_part}"
            host_header = parsed.netloc
        else:
            host_header = f"{self._bucket}.{parsed.netloc}"
            canonical_uri = key_part or "/"
        url = f"{parsed.scheme}://{host_header}{canonical_uri}"
        return url, canonical_uri, host_header

    def _signed_headers(
        self,
        *,
        method: str,
        canonical_uri: str,
        host_header: str,
        body: bytes,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, str]:
        now = datetime.now(UTC)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = amz_date[:8]
        payload_hash = hashlib.sha256(body).hexdigest()

        canonical_headers = (
            f"host:{host_header}\n"
            f"x-amz-content-sha256:{payload_hash}\n"
            f"x-amz-date:{amz_date}\n"
        )
        signed_headers = "host;x-amz-content-sha256;x-amz-date"
        canonical_request = (
            f"{method}\n{canonical_uri}\n\n{canonical_headers}\n{signed_headers}\n{payload_hash}"
        )
        credential_scope = f"{date_stamp}/{self._region}/s3/aws4_request"
        string_to_sign = (
            "AWS4-HMAC-SHA256\n"
            f"{amz_date}\n"
            f"{credential_scope}\n"
            f"{hashlib.sha256(canonical_request.encode('utf-8')).hexdigest()}"
        )

        k_date = _hmac_sha256(("AWS4" + self._secret_key).encode("utf-8"), date_stamp)
        k_region = hmac.new(k_date, self._region.encode("utf-8"), hashlib.sha256).digest()
        k_service = hmac.new(k_region, b"s3", hashlib.sha256).digest()
        k_signing = hmac.new(k_service, b"aws4_request", hashlib.sha256).digest()
        signature = hmac.new(
            k_signing, string_to_sign.encode("utf-8"), hashlib.sha256
        ).hexdigest()

        headers = {
            "Host": host_header,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
            "Authorization": (
                f"AWS4-HMAC-SHA256 Credential={self._access_key}/{credential_scope}, "
                f"SignedHeaders={signed_headers}, Signature={signature}"
            ),
        }
        if extra_headers:
            headers.update(extra_headers)
        return headers

    def ensure_bucket(self) -> None:
        """Verify quarantine bucket exists or create it cleanly (for MinIO/local staging)."""
        url, canonical_uri, host_header = self._build_target(None)
        head_resp = self._client.head(
            url,
            headers=self._signed_headers(
                method="HEAD", canonical_uri=canonical_uri, host_header=host_header, body=b""
            ),
        )
        if head_resp.status_code == 200:
            return
        if head_resp.status_code == 404:
            put_resp = self._client.put(
                url,
                headers=self._signed_headers(
                    method="PUT", canonical_uri=canonical_uri, host_header=host_header, body=b""
                ),
            )
            if put_resp.status_code in {200, 204, 409}:
                return
            raise RuntimeError(f"Failed creating quarantine bucket ({put_resp.status_code})")
        raise RuntimeError(f"Quarantine bucket check failed ({head_resp.status_code})")

    def put_object(self, *, tenant_id: uuid.UUID, data: bytes) -> StoredBlobResult:
        object_key = f"{tenant_id}/{uuid.uuid4().hex}"
        _validate_tenant_object_key(tenant_id, object_key)
        url, canonical_uri, host_header = self._build_target(object_key)
        headers = self._signed_headers(
            method="PUT",
            canonical_uri=canonical_uri,
            host_header=host_header,
            body=data,
            extra_headers={"Content-Type": "application/octet-stream"},
        )
        resp = self._client.put(url, content=data, headers=headers)
        if resp.status_code not in {200, 201, 204}:
            raise RuntimeError(f"S3 quarantine upload failed ({resp.status_code})")
        digest = hashlib.sha256(data).hexdigest()
        return StoredBlobResult(object_key=object_key, sha256=digest, size_bytes=len(data))

    def get_object(self, *, tenant_id: uuid.UUID, object_key: str) -> bytes:
        _validate_tenant_object_key(tenant_id, object_key)
        url, canonical_uri, host_header = self._build_target(object_key)
        headers = self._signed_headers(
            method="GET",
            canonical_uri=canonical_uri,
            host_header=host_header,
            body=b"",
        )
        resp = self._client.get(url, headers=headers)
        if resp.status_code == 404:
            raise FileNotFoundError("Quarantined object not found")
        if resp.status_code != 200:
            raise RuntimeError(f"S3 quarantine retrieval failed ({resp.status_code})")
        return resp.content


def build_storage_adapter(settings: Settings) -> ObjectStoragePort:
    """Instantiate configured ObjectStoragePort implementation."""
    signing_secret = settings.secret_key.get_secret_value()
    if settings.storage_mode == "s3":
        is_local = settings.app_env in {"local", "test"}
        return S3QuarantineStorageAdapter(
            endpoint_url=settings.s3_endpoint_url,
            bucket_name=settings.s3_bucket_name,
            access_key=settings.s3_access_key.get_secret_value(),
            secret_key=settings.s3_secret_key.get_secret_value(),
            signing_secret=signing_secret,
            region=settings.s3_region,
            use_path_style=settings.s3_use_path_style,
            require_https=not is_local,
            allow_private_ips=is_local,
        )
    return LocalQuarantineStorageAdapter(
        base_dir=settings.quarantine_storage_dir,
        signing_secret=signing_secret,
    )
