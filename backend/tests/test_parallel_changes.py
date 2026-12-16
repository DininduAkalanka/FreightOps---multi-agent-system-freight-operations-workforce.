"""NFR-10 (TC-16, TC-21): of several changes to one record at the same moment, one is saved."""

from __future__ import annotations

from contextlib import ExitStack
from pathlib import Path
from typing import Any

import pytest
from app.customers.models import Customer
from app.main import create_app
from app.privacy.models import DeletionTombstone
from app.workflows.models import Job
from fastapi.testclient import TestClient
from httpx import Response
from tests import test_parallel_duplicate_requests as parallel

workspace = parallel.workspace
pytestmark = parallel.pytestmark

_ROUNDS = range(1, 6)


def _assert_only_one_saved(responses: list[Response], *, saved: int, refused_code: str) -> None:
    codes = sorted(r.status_code for r in responses)
    assert codes == [saved] + [409] * (len(responses) - 1), [r.text for r in responses]
    assert {r.json()["code"] for r in responses if r.status_code == 409} == {refused_code}


def _create_customer(ws: Any, external_ref: str) -> Response:
    response: Response = ws.client.post(
        "/api/v1/customers",
        headers=ws.headers["coordinator"],
        json={
            "name": "Parallel Shipper",
            "external_ref": external_ref,
            "contact_email": "ops@shipper.example.invalid",
        },
    )
    return response


@pytest.mark.parametrize("confirming", [0, 2], ids=["corrections", "corrections-and-confirmations"])
def test_inquiry_changes_never_overwrite_each_other(workspace: Any, confirming: int) -> None:
    coordinator = workspace.headers["coordinator"]
    for _ in _ROUNDS:
        created = workspace.client.post(
            "/api/v1/inquiries",
            headers=coordinator,
            json={
                "mode": "air",
                "origin_namespace": "IATA",
                "origin_code": "FRA",
                "destination_namespace": "IATA",
                "destination_code": "ORD",
                "gross_weight": "350",
                "weight_unit": "kg",
                "readiness_date": "2026-06-15",
            },
        ).json()
        path = f"/api/v1/inquiries/{created['id']}"

        def change(copy: int, path: str = path) -> Response:
            if copy < confirming:
                response: Response = workspace.client.post(
                    f"{path}/confirm",
                    headers=coordinator,
                    json={"revision": 1, "expected_version": 1},
                )
            else:
                response = workspace.client.patch(
                    path,
                    headers=coordinator,
                    json={
                        "expected_version": 1,
                        "correction_reason": f"Correction {copy}",
                        "gross_weight": str(400 + copy),
                    },
                )
            return response

        responses = parallel._send_together(change)
        _assert_only_one_saved(responses, saved=200, refused_code="INQUIRY_VERSION_CONFLICT")
        after = workspace.client.get(path, headers=coordinator).json()
        assert after["version"] == 2
        # Nobody confirmed a corrected revision, so it must still wait for review.
        assert (after["status"] == "confirmed") == (after["current_revision"] == 1)


def test_shipment_changes_never_overwrite_each_other(workspace: Any) -> None:
    coordinator = workspace.headers["coordinator"]
    customer = _create_customer(workspace, "SHIP-CUST").json()
    for number in _ROUNDS:
        shipment = workspace.client.post(
            "/api/v1/shipments",
            headers=coordinator,
            json={
                "customer_id": customer["id"],
                "external_ref": f"SHP-{number}",
                "mode": "air",
                "origin_code": "FRA",
                "destination_code": "ORD",
            },
        ).json()
        responses = parallel._send_together(
            lambda copy, shipment=shipment: workspace.client.patch(  # type: ignore[misc]
                f"/api/v1/shipments/{shipment['id']}",
                headers=coordinator,
                json={"expected_version": 1, "status": "booked"}
                if copy % 2
                else {
                    "expected_version": 1,
                    "status": "cancelled",
                    "cancellation_reason": "Customer withdrew",
                },
            )
        )
        _assert_only_one_saved(responses, saved=200, refused_code="SHIPMENT_VERSION_CONFLICT")


def test_deletion_request_runs_once(workspace: Any) -> None:
    admin = workspace.headers["tenant_admin"]
    for number in _ROUNDS:
        customer = _create_customer(workspace, f"DEL-{number}").json()
        request = workspace.client.post(
            "/api/v1/deletion-requests",
            headers=admin,
            json={
                "subject_type": "customer",
                "subject_id": customer["id"],
                "legal_basis": "Erasure request",
            },
        ).json()
        responses = parallel._send_together(
            lambda _, request=request: workspace.client.post(  # type: ignore[misc]
                f"/api/v1/deletion-requests/{request['id']}/execute",
                headers=admin,
                json={"expected_version": 1},
            )
        )
        _assert_only_one_saved(responses, saved=200, refused_code="DELETION_VERSION_CONFLICT")
        assert workspace.count(DeletionTombstone) == number


def test_document_upload_is_finished_once(workspace: Any) -> None:
    coordinator = workspace.headers["coordinator"]
    pdf = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF"
    # Separate app instances stand in for the several server processes used in hosting.
    with ExitStack() as stack:
        servers = [
            stack.enter_context(
                TestClient(
                    create_app(workspace.settings, engine=workspace.engine),
                    raise_server_exceptions=False,
                )
            )
            for _ in range(parallel._COPIES)
        ]
        for number in _ROUNDS:
            registered = workspace.client.post(
                "/api/v1/documents",
                headers=coordinator,
                json={
                    "filename": f"invoice-{number}.pdf",
                    "declared_mime": "application/pdf",
                    "expected_bytes": len(pdf),
                },
            ).json()
            responses = parallel._send_together(
                lambda copy, registered=registered: servers[copy].post(  # type: ignore[misc]
                    f"/api/v1/documents/{registered['document_id']}/complete",
                    headers={**coordinator, "X-Upload-Token": registered["upload_token"]},
                    files={"file": ("invoice.pdf", pdf, "application/pdf")},
                )
            )
            _assert_only_one_saved(
                responses, saved=200, refused_code="DOCUMENT_ALREADY_COMPLETED"
            )
            assert workspace.count(Job) == number
            stored = Path(workspace.settings.quarantine_storage_dir).rglob("*")
            assert sum(1 for item in stored if item.is_file()) == number


def test_customer_reference_is_taken_once(workspace: Any) -> None:
    for number in _ROUNDS:
        responses = parallel._send_together(
            lambda _, number=number: _create_customer(  # type: ignore[misc]
                workspace, f"CUST-{number}"
            )
        )
        _assert_only_one_saved(responses, saved=201, refused_code="CUSTOMER_EXT_REF_EXISTS")
        assert workspace.count(Customer) == number
