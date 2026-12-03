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
    s3_endpoint_url: str = "http://localhost:9000"
    s3_bucket_name: str = "freightops-local-quarantine"
    s3_access_key: SecretStr = SecretStr("local_synthetic_minio_key")
    s3_secret_key: SecretStr = SecretStr("local_synthetic_minio_secret")
    quarantine_storage_dir: str = ".local-storage/quarantine"
    max_upload_bytes: int = Field(default=20 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)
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
    access_token_ttl_seconds: int = Field(default=3600, ge=60, le=86400)

    # AI / Model Gateway (P0: mock or allowlisted provider only; no silent fallback)
    model_gateway_mode: Literal["mock", "disabled"] = "mock"
    ai_kill_switch_enabled: bool = False

    # Synthetic data guard (must remain False outside local/test)
    allow_synthetic_seed: bool = False

    # P1 / P2 Deferred Capability Flags (MUST remain False in P0)
    enable_outbound_send: bool = False
    enable_native_mail: bool = False
    enable_carrier_tracking: bool = False
    enable_invoice_reconciliation: bool = False

    @model_validator(mode="after")
    def _enforce_security_and_scope_guards(self) -> Settings:
        if self.app_env in {"staging", "production"}:
            if self.oidc_mode == "mock":
                raise ValueError("oidc_mode='mock' is forbidden in staging or production")
            if self.allow_synthetic_seed:
                raise ValueError("allow_synthetic_seed cannot be True in staging or production")
            if self.model_gateway_mode == "mock":
                raise ValueError("model_gateway_mode='mock' is forbidden in staging or production")

            for field_name in ("secret_key", "webhook_signing_secret", "s3_secret_key"):
                raw_val = getattr(self, field_name).get_secret_value().strip()
                if raw_val.lower() in _INSECURE_PLACEHOLDERS or len(raw_val) < 24:
                    raise ValueError(
                        f"{field_name} must be a high-entropy secret outside local/test"
                    )

        # P0 hard guard: deferred capabilities cannot be turned on in P0 baseline
        if (
            self.enable_outbound_send
            or self.enable_native_mail
            or self.enable_carrier_tracking
            or self.enable_invoice_reconciliation
        ):
            raise ValueError(
                "Deferred P1/P2 capabilities (outbound send, native mail, tracking, finance) "
                "are prohibited in P0 baseline"
            )

        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
