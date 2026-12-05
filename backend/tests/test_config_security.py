"""Security configuration guard tests (SEC-07, P0 scope guards)."""

from __future__ import annotations

import pytest
from app.core.config import Settings
from app.core.errors import redact_dict
from pydantic import SecretStr, ValidationError


def test_production_rejects_mock_oidc_and_placeholder_secrets() -> None:
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            oidc_mode="mock",
            model_gateway_mode="disabled",
            secret_key=SecretStr("x" * 32),
            webhook_signing_secret=SecretStr("y" * 32),
            s3_secret_key=SecretStr("z" * 32),
        )


def test_production_rejects_placeholder_secret_even_with_oidc() -> None:
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            oidc_mode="oidc",
            model_gateway_mode="disabled",
            secret_key=SecretStr("local-synthetic-secret-do-not-use-in-prod"),
            webhook_signing_secret=SecretStr("y" * 32),
            s3_secret_key=SecretStr("z" * 32),
        )


def test_production_rejects_synthetic_seed_flag() -> None:
    with pytest.raises(ValidationError):
        Settings(
            app_env="staging",
            oidc_mode="oidc",
            model_gateway_mode="disabled",
            allow_synthetic_seed=True,
            secret_key=SecretStr("a" * 32),
            webhook_signing_secret=SecretStr("b" * 32),
            s3_secret_key=SecretStr("c" * 32),
        )


def test_all_phase2_capabilities_default_disabled() -> None:
    cfg = Settings(app_env="test")
    assert cfg.enable_knowledge_rag is False
    assert cfg.enable_outbound_send is False
    assert cfg.enable_native_mail is False
    assert cfg.enable_carrier_tracking is False
    assert cfg.enable_invoice_reconciliation is False


def test_production_rejects_mock_native_mail_or_tracking() -> None:
    for field in ("enable_native_mail", "enable_carrier_tracking"):
        with pytest.raises(ValidationError):
            Settings(
                app_env="production",
                oidc_mode="oidc",
                oidc_jwks_url="https://idp.example.invalid/jwks.json",
                model_gateway_mode="disabled",
                secret_key=SecretStr("x" * 32),
                webhook_signing_secret=SecretStr("y" * 32),
                s3_secret_key=SecretStr("z" * 32),
                **{field: True},
            )


def test_production_rejects_mock_or_unallowlisted_outbound_dispatch() -> None:
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            oidc_mode="oidc",
            oidc_jwks_url="https://idp.example.invalid/jwks.json",
            model_gateway_mode="disabled",
            enable_outbound_send=True,
            outbound_provider_mode="mock",
            secret_key=SecretStr("x" * 32),
            webhook_signing_secret=SecretStr("y" * 32),
            s3_secret_key=SecretStr("z" * 32),
        )
    with pytest.raises(ValidationError):
        Settings(
            app_env="staging",
            oidc_mode="oidc",
            oidc_jwks_url="https://idp.example.invalid/jwks.json",
            model_gateway_mode="disabled",
            enable_outbound_send=True,
            outbound_provider_mode="webhook",
            outbound_webhook_url="http://hook.example.invalid/send",
            outbound_allowed_hosts=["hook.example.invalid"],
            secret_key=SecretStr("x" * 32),
            webhook_signing_secret=SecretStr("y" * 32),
            s3_secret_key=SecretStr("z" * 32),
        )


def test_redact_dict_masks_sensitive_fields() -> None:
    cleaned = redact_dict(
        {
            "tenant_id": "t-1",
            "api_secret": "super-secret",
            "oauth_token": "tok-123",
            "signed_url": "https://minio.invalid/obj?sig=abc",
            "status": "ok",
        }
    )
    assert cleaned["tenant_id"] == "t-1"
    assert cleaned["status"] == "ok"
    assert cleaned["api_secret"] == "[REDACTED]"
    assert cleaned["oauth_token"] == "[REDACTED]"
    assert cleaned["signed_url"] == "[REDACTED]"
