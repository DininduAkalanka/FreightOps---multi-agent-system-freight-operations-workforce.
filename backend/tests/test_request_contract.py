"""SEC-05: every JSON request refuses fields it does not know, so no check is skipped."""

from __future__ import annotations

from typing import Any

from app.main import create_app

# A correction may give its version in the If-Match header instead; the service needs one of them.
# A submission is bound to an exact revision and version; the approval decision needs the hash.
_OPTIONAL_CHECKS = {
    "InquiryCorrectionIn": {"expected_version"},
    "QuoteSubmitIn": {"expected_payload_hash"},
}


def _open_objects(schema: Any, schemas: dict[str, Any], seen: set[str]) -> set[str]:
    """Names of the models reachable from a request body that would ignore unknown fields."""
    found: set[str] = set()
    if isinstance(schema, dict):
        name = str(schema.get("$ref", "")).rsplit("/", 1)[-1]
        if name and name not in seen:
            seen.add(name)
            model = schemas[name]
            if model.get("type") == "object" and model.get("additionalProperties") is not False:
                found.add(name)
            found |= _open_objects(model, schemas, seen)
        for value in schema.values():
            found |= _open_objects(value, schemas, seen)
    elif isinstance(schema, list):
        for value in schema:
            found |= _open_objects(value, schemas, seen)
    return found


def test_json_requests_refuse_unknown_fields(test_settings: Any) -> None:
    spec = create_app(test_settings).openapi()
    open_models: set[str] = set()
    checked = 0
    for path in spec["paths"].values():
        for operation in path.values():
            content = operation.get("requestBody", {}).get("content", {})
            if "application/json" in content:
                checked += 1
                open_models |= _open_objects(
                    content["application/json"]["schema"], spec["components"]["schemas"], set()
                )
    assert checked > 30
    assert open_models == set()


def test_version_checks_cannot_be_left_out(test_settings: Any) -> None:
    schemas = create_app(test_settings).openapi()["components"]["schemas"]
    for name, model in schemas.items():
        if not name.endswith("In"):
            continue
        checks = {field for field in model.get("properties", {}) if field.startswith("expected_")}
        assert checks <= set(model.get("required", [])) | _OPTIONAL_CHECKS.get(name, set()), name
