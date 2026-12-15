"""Application configuration and strict P0 safety boundary validation."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_PLACEHOLDERS = frozenset(
    {
        "",
        "change-me",
        "changeme",
        "dev-only-insecure-placeholder",
        "local-synthetic-secret-do-not-use-in-prod",
        "local-synthetic-webhook-secret-do-not-use-in-prod",
        "minioadmin",
    }
)


class Settings(BaseSettings):
    """Typed runtime settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "FreightOps AI"
    app_version: str = "0.1.0"
    app_env: Literal["local", "test", "staging", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Network & CORS
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)
    cors_allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )

    # Database & Queue (runtime role must be non-owner NOBYPASSRLS; migrations use separate URL)
    database_url: str = (
        "postgresql+psycopg://freightops_app:local_synthetic_pw@localhost:5432/freightops"
    )
    migration_database_url: str | None = None
    redis_url: str = "redis://localhost:6379/0"

    # Object storage (quarantine & raw artifacts)
    storage_mode: Literal["local", "s3"] = "local"
    s3_endpoint_url: str = "http://localhost:9000"
    s3_region: str = "us-east-1"
    s3_use_path_style: bool = True
    s3_bucket_name: str = "freightops-local-quarantine"
    s3_access_key: SecretStr = SecretStr("local_synthetic_minio_key")
    s3_secret_key: SecretStr = SecretStr("local_synthetic_minio_secret")
    quarantine_storage_dir: str = ".local-storage/quarantine"
    max_upload_bytes: int = Field(default=20 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)
    # SEC-12: largest request body, except file uploads and the signed email webhook.
    max_request_body_bytes: int = Field(
        default=3 * 1024 * 1024, ge=1024 * 1024, le=10 * 1024 * 1024
    )
    max_email_attachments: int = Field(default=10, ge=1, le=25)
    webhook_replay_window_seconds: int = Field(default=300, ge=30, le=3600)

    # Security & Auth
    secret_key: SecretStr = SecretStr("local-synthetic-secret-do-not-use-in-prod")
    webhook_signing_secret: SecretStr = SecretStr(
        "local-synthetic-webhook-secret-do-not-use-in-prod"
    )
    oidc_mode: Literal["mock", "oidc"] = "mock"
    oidc_issuer_url: str = "https://mock-oidc.example.invalid"
    oidc_audience: str = "freightops-local"
    oidc_jwks_url: str | None = None
    oidc_jwks_cache_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    oidc_allowed_algorithms: tuple[str, ...] = ("RS256", "ES256")
    oidc_allow_insecure_local: bool = False
    access_token_ttl_seconds: int = Field(default=3600, ge=60, le=86400)
    # Sensitive actions require an interactive sign-in at most this long ago.
    reauth_max_age_seconds: int = Field(default=900, ge=60, le=3600)

    # AI / Model Gateway (P0: mock, allowlisted HTTP, or disabled; no silent fallback)
    model_gateway_mode: Literal["mock", "http", "disabled"] = "mock"
    model_gateway_url: str | None = None
    model_gateway_api_key: SecretStr = SecretStr("")
    model_gateway_provider_name: str = "http_gateway"
    model_gateway_model_id: str = "freightops-structured-v1"
    model_gateway_timeout_seconds: float = Field(default=20.0, ge=1.0, le=60.0)
    model_gateway_allowed_hosts: list[str] = Field(default_factory=list)
    model_gateway_allow_insecure_local: bool = False
    ai_kill_switch_enabled: bool = False

    # Synthetic data guard (must remain False outside local/test)
    allow_synthetic_seed: bool = False

    # SEC-12 API request rate limiting (per API process; mandatory in staging/production)
    rate_limit_enabled: bool = True
    rate_limit_default_per_minute: int = Field(default=600, ge=10, le=100_000)
    rate_limit_strict_per_minute: int = Field(default=30, ge=1, le=10_000)
    rate_limit_trusted_proxy_hops: int = Field(default=0, ge=0, le=5)
    rate_limit_max_tracked_clients: int = Field(default=50_000, ge=1_000, le=1_000_000)

    # P1 Approved Capability Flags (feature-flagged, disabled by default)
    enable_knowledge_rag: bool = False
    enable_outbound_send: bool = False
    outbound_provider_mode: Literal["mock", "webhook", "disabled"] = "mock"
    outbound_webhook_url: str | None = None
    outbound_allowed_hosts: list[str] = Field(default_factory=list)
    outbound_timeout_seconds: float = Field(default=10.0, ge=1.0, le=30.0)
    outbound_allow_insecure_local: bool = False
    enable_native_mail: bool = False
    native_mail_provider_mode: Literal["mock", "oauth", "disabled"] = "mock"
    enable_carrier_tracking: bool = False
    carrier_tracking_provider_mode: Literal["mock", "api", "disabled"] = "mock"
    tracking_stale_threshold_hours: int = Field(default=24, ge=1, le=168)

    # P2 Approved Capability Flags (feature-flagged, disabled by default)
    enable_invoice_reconciliation: bool = False

    @model_validator(mode="after")
    def _enforce_security_and_scope_guards(self) -> Settings:
        if self.app_env in {"staging", "production"}:
            if self.oidc_mode == "mock":
                raise ValueError("oidc_mode='mock' is forbidden in staging or production")
            if self.allow_synthetic_seed:
                raise ValueError("allow_synthetic_seed cannot be True in staging or production")
            if not self.rate_limit_enabled:
                raise ValueError("rate_limit_enabled cannot be False in staging or production")
            if self.model_gateway_mode == "mock":
                raise ValueError("model_gateway_mode='mock' is forbidden in staging or production")
            if self.model_gateway_mode == "http":
                if not self.model_gateway_url or not self.model_gateway_url.startswith("https://"):
                    raise ValueError(
                        "model_gateway_url must use https:// when HTTP gateway is enabled"
                    )
                if not self.model_gateway_allowed_hosts:
                    raise ValueError(
                        "model_gateway_allowed_hosts must be configured for HTTP model gateway"
                    )
                if not self.model_gateway_api_key.get_secret_value().strip():
                    raise ValueError(
                        "model_gateway_api_key must be configured outside local/test"
                    )
            if self.storage_mode == "s3" and not self.s3_endpoint_url.startswith("https://"):
                raise ValueError(
                    "s3_endpoint_url must use https:// outside local/test"
                )

            for field_name in ("secret_key", "webhook_signing_secret", "s3_secret_key"):
                raw_val = getattr(self, field_name).get_secret_value().strip()
                if raw_val.lower() in _INSECURE_PLACEHOLDERS or len(raw_val) < 24:
                    raise ValueError(
                        f"{field_name} must be a high-entropy secret outside local/test"
                    )

        # P1 outbound send production/staging hardening when explicitly enabled
        if self.enable_outbound_send and self.app_env in {"staging", "production"}:
            if self.outbound_provider_mode == "mock":
                raise ValueError(
                    "outbound_provider_mode='mock' is forbidden in staging or production"
                )
            if self.outbound_provider_mode == "webhook":
                if (
                    not self.outbound_webhook_url
                    or not self.outbound_webhook_url.startswith("https://")
                ):
                    raise ValueError(
                        "outbound_webhook_url must use https:// when webhook enabled"
                    )
                if not self.outbound_allowed_hosts:
                    raise ValueError(
                        "outbound_allowed_hosts must be configured for webhook outbound dispatch"
                    )

        # P1 native mail & carrier tracking staging/production guards when enabled
        if self.app_env in {"staging", "production"}:
            if self.enable_native_mail and self.native_mail_provider_mode == "mock":
                raise ValueError(
                    "native_mail_provider_mode='mock' is forbidden in staging or production"
                )
            if self.enable_carrier_tracking and self.carrier_tracking_provider_mode == "mock":
                raise ValueError(
                    "carrier_tracking_provider_mode='mock' is forbidden in staging or production"
                )

        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
