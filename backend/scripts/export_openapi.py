"""Generate canonical OpenAPI 3.1 contract snapshot for CI contract-diff verification."""

from __future__ import annotations

import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


def generate_openapi_dict() -> dict[str, object]:
    settings = Settings(
        app_env="test",
        oidc_mode="mock",
        model_gateway_mode="mock",
        database_url="sqlite+pysqlite:///:memory:",
    )
    app = create_app(settings=settings)
    return app.openapi()


def main() -> int:
    out_path = _REPO_ROOT / "specs" / "openapi.generated.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    schema = generate_openapi_dict()
    out_path.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    paths = schema.get("paths")
    path_count = len(paths) if isinstance(paths, dict) else 0
    print(f"Wrote OpenAPI contract ({path_count} paths) to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
