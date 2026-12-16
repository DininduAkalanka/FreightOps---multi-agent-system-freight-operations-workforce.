"""NFR-10 (TC-21, TC-23 to TC-27): simultaneous changes in the features that are off by default."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from app.inbox.models import Email
from app.integrations.native_mail import MockNativeMailAdapter, OAuthTokenExchangeResult
from app.integrations.outbound import MockOutboundDispatchAdapter
from app.main import create_app
from app.tracking.models import TrackingEvent
from fastapi.testclient import TestClient
from httpx import Response
from tests import test_parallel_duplicate_requests as parallel
from tests.test_parallel_changes import _assert_only_one_saved, _create_customer

workspace = parallel.workspace
pytestmark = parallel.pytestmark

_ROUNDS = range(1, 6)


@pytest.fixture
def optional(workspace: Any) -> Iterator[Any]:
    """The same workspace with the optional features switched on, using labelled mocks."""
    settings = workspace.settings.model_copy(
        update={
            "enable_knowledge_rag": True,
            "enable_outbound_send": True,
            "enable_native_mail": True,
            "enable_carrier_tracking": True,
            "enable_invoice_reconciliation": True,
        }
    )
    app = create_app(settings, engine=workspace.engine)
    app.state.outbound_dispatcher = MockOutboundDispatchAdapter(forced_outcome="UNKNOWN_EFFECT")
    with TestClient(app, raise_server_exceptions=False) as client:
        workspace.client = client
        yield workspace


def _post(ws: Any, role: str, path: str, body: dict[str, Any], **headers: str) -> Response:
    response: Response = ws.client.post(
        f"/api/v1{path}", headers={**ws.headers[role], **headers}, json=body
    )
    return response


def _ok(response: Response) -> Any:
    assert response.status_code in {200, 201}, response.text
    return response.json()


def _approved_quote(ws: Any) -> dict[str, Any]:
    rates = {"name": "Parallel", "csv_content": parallel._CSV}
    version = _ok(_post(ws, "pricing_officer", "/rate-imports", rates))
    _ok(_post(ws, "reviewer", f"/rate-versions/{version['id']}/publish", {"expected_version": 1}))
    request = {
        "mode": "air",
        "origin_namespace": "IATA",
        "origin_code": "FRA",
        "destination_namespace": "IATA",
        "destination_code": "ORD",
        "gross_weight": "350",
        "weight_unit": "kg",
        "readiness_date": "2026-06-15",
    }
    inquiry = _ok(_post(ws, "coordinator", "/inquiries", request))
    confirm = {"revision": 1, "expected_version": 1}
    _ok(_post(ws, "coordinator", f"/inquiries/{inquiry['id']}/confirm", confirm))
    body = {
        "inquiry_id": inquiry["id"],
        "inquiry_revision": 1,
        "rate_version_id": version["id"],
        "currency": "USD",
    }
    quote = _ok(_post(ws, "coordinator", "/quotes", body))
    payload_hash = quote["revisions"][0]["payload_hash"]
    submit = {"revision": 1, "expected_version": 1, "expected_payload_hash": payload_hash}
    approval = _ok(_post(ws, "coordinator", f"/quotes/{quote['id']}/submit", submit))
    decision = {
        "decision": "approved",
        "reason": "Checked",
        "expected_payload_hash": payload_hash,
        "expected_version": 1,
    }
    _ok(_post(ws, "reviewer", f"/approvals/{approval['id']}/decision", decision))
    return {"id": quote["id"], "payload_hash": payload_hash}


def _start_mailbox(ws: Any, number: int) -> dict[str, Any]:
    body = {
        "provider": "gmail",
        "mailbox_address": f"ops-{number}@acme.example.invalid",
        "account_binding": f"acct-{number}",
        "scopes": ["https://www.googleapis.com/auth/gmail.readonly"],
    }
    started: dict[str, Any] = _ok(_post(ws, "tenant_admin", "/mail-connections/start", body))
    return started


def _finish_mailbox(ws: Any, started: dict[str, Any]) -> Response:
    body = {
        "code": "synthetic-code",
        "state": started["state"],
        "account_binding": started["account_binding"],
    }
    path = f"/mail-connections/{started['connection_id']}/callback"
    return _post(ws, "tenant_admin", path, body)


def _revoke_mailbox(ws: Any, started: dict[str, Any]) -> Response:
    path = f"/mail-connections/{started['connection_id']}/revoke"
    return _post(ws, "tenant_admin", path, {"reason": "No longer needed"})


def _mailbox_status(ws: Any, started: dict[str, Any]) -> str:
    listed = ws.client.get("/api/v1/mail-connections", headers=ws.headers["tenant_admin"])
    return str(
        next(c["status"] for c in _ok(listed)["items"] if c["id"] == started["connection_id"])
    )


def test_unclear_send_gets_one_answer(optional: Any) -> None:
    quote = _approved_quote(optional)
    for number in _ROUNDS:
        sent = _post(
            optional,
            "coordinator",
            f"/quotes/{quote['id']}/send",
            {
                "recipient_email": f"buyer-{number}@shipper.example.invalid",
                "expected_payload_hash": quote["payload_hash"],
            },
            **{"Idempotency-Key": f"send-{number}"},
        )
        assert sent.status_code == 504, sent.text
        effects = optional.client.get(
            f"/api/v1/quotes/{quote['id']}/outbound-effects",
            headers=optional.headers["coordinator"],
        )
        effect = next(e for e in _ok(effects)["items"] if e["state"] == "unknown_effect_frozen")
        responses = parallel._send_together(
            lambda copy, effect=effect: _post(  # type: ignore[misc]
                optional,
                "reviewer",
                f"/outbound-effects/{effect['id']}/reconcile",
                {
                    "outcome": "confirmed_sent" if copy % 2 else "confirmed_not_sent",
                    "reason": "Checked with the provider",
                    "expected_version": effect["version"],
                },
            )
        )
        _assert_only_one_saved(responses, saved=200, refused_code="OUTBOUND_NOT_FROZEN")


def test_invoice_review_note_is_saved_once(optional: Any) -> None:
    quote = _approved_quote(optional)
    for number in _ROUNDS:
        record = _ok(
            _post(
                optional,
                "reviewer",
                "/finance/reconciliations",
                {
                    "quote_id": quote["id"],
                    "invoice_number": f"INV-{number}",
                    "vendor_name": "Synthetic Carrier",
                    "invoice_currency": "USD",
                    "invoice_total": "1200.00",
                    "invoice_lines": [{"charge_code": "FREIGHT", "amount": "1200.00"}],
                },
            )
        )
        responses = parallel._send_together(
            lambda copy, record=record: _post(  # type: ignore[misc]
                optional,
                "reviewer",
                f"/finance/reconciliations/{record['id']}/acknowledge",
                {"review_note": f"Note {copy}", "expected_version": 1},
            )
        )
        _assert_only_one_saved(responses, saved=200, refused_code="STALE_VERSION")


@pytest.mark.parametrize("other", ["reindex", "revoke"])
def test_guidance_approval_covers_only_what_was_reviewed(optional: Any, other: str) -> None:
    for number in _ROUNDS:
        created = _ok(
            _post(
                optional,
                "pricing_officer",
                "/knowledge/documents",
                {"title": f"Packing guide {number}", "content": "Use dry and insulated boxes."},
            )
        )
        path = f"/knowledge/documents/{created['id']}"

        def change(copy: int, path: str = path, created: Any = created) -> Response:
            if copy % 2:
                return _post(
                    optional,
                    "reviewer",
                    f"{path}/approve",
                    {
                        "expected_doc_version": 1,
                        "expected_source_sha256": created["source_sha256"],
                    },
                )
            if other == "reindex":
                body = {"content": f"Changed guidance {copy} that nobody reviewed."}
                return _post(optional, "pricing_officer", f"{path}/reindex", body)
            return _post(optional, "tenant_admin", f"{path}/revoke", {"reason": "Out of date"})

        responses = parallel._send_together(change)
        assert {r.status_code for r in responses} <= {200, 409}, [r.text for r in responses]
        listed = optional.client.get(
            "/api/v1/knowledge/documents", headers=optional.headers["tenant_admin"]
        )
        after = next(d for d in _ok(listed)["items"] if d["id"] == created["id"])
        # Both reindex copies (or a revoke) always go through, so the approval never survives.
        assert after["status"] == ("draft" if other == "reindex" else "revoked")
        if other == "reindex":
            assert after["doc_version"] == 3


def test_mailbox_revoked_during_consent_stays_revoked(optional: Any) -> None:
    during_exchange: list[Callable[[], Response]] = []

    class RevokedDuringExchange(MockNativeMailAdapter):
        def exchange_code(
            self, *, provider: str, code: str, account_binding: str, scopes: tuple[str, ...]
        ) -> OAuthTokenExchangeResult:
            assert during_exchange[0]().status_code == 200
            return super().exchange_code(
                provider=provider, code=code, account_binding=account_binding, scopes=scopes
            )

    adapter = RevokedDuringExchange()
    optional.client.app.state.native_mail_adapter = adapter
    started = _start_mailbox(optional, 1)
    during_exchange.append(lambda: _revoke_mailbox(optional, started))

    finished = _finish_mailbox(optional, started)

    assert finished.status_code == 409, finished.text
    assert finished.json()["code"] == "OAUTH_STATE_NOT_PENDING"
    assert _mailbox_status(optional, started) == "revoked"
    # The token from the exchange is unused, so it must not stay valid at the provider.
    assert len(adapter.revoked_tokens) == 1


def test_accepted_mailbox_revoke_always_holds(optional: Any) -> None:
    optional.client.app.state.native_mail_adapter = MockNativeMailAdapter()
    for number in _ROUNDS:
        started = _start_mailbox(optional, number)
        responses = parallel._send_together(
            lambda copy, started=started: (  # type: ignore[misc]
                _finish_mailbox(optional, started)
                if copy % 2
                else _revoke_mailbox(optional, started)
            )
        )
        assert {r.status_code for r in responses} <= {200, 409}, [r.text for r in responses]
        if any(responses[copy].status_code == 200 for copy in (0, 2)):
            assert _mailbox_status(optional, started) == "revoked"


def test_mailbox_and_tracking_syncs_store_each_item_once(optional: Any) -> None:
    optional.client.app.state.native_mail_adapter = MockNativeMailAdapter()
    customer = _ok(_create_customer(optional, "SYNC-CUST"))
    emails = events = 0
    for number in _ROUNDS:
        started = _start_mailbox(optional, number)
        _ok(_finish_mailbox(optional, started))
        path = f"/mail-connections/{started['connection_id']}/sync"
        responses = parallel._send_together(
            lambda _, path=path: _post(optional, "coordinator", path, {})  # type: ignore[misc]
        )
        counts = sorted(_ok(r)["ingested_count"] for r in responses)
        assert counts[:-1] == [0, 0, 0]
        assert counts[-1] > 0
        emails += counts[-1]
        assert optional.count(Email) == emails

        shipment = {
            "customer_id": customer["id"],
            "external_ref": f"SHP-{number}",
            "mode": "air",
            "origin_code": "FRA",
            "destination_code": "ORD",
        }
        created = _ok(_post(optional, "coordinator", "/shipments", shipment))
        path = f"/shipments/{created['id']}/tracking/sync"
        responses = parallel._send_together(
            lambda _, path=path: _post(optional, "coordinator", path, {})  # type: ignore[misc]
        )
        counts = sorted(_ok(r)["ingested_new_count"] for r in responses)
        assert counts[:-1] == [0, 0, 0]
        assert counts[-1] > 0
        events += counts[-1]
        assert optional.count(TrackingEvent) == events
