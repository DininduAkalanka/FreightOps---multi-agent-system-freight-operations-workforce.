"""Generate deterministic CycloneDX 1.5 JSON SBOM from pinned repo manifests (TC-34)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
_REQ_RX = re.compile(r"^([A-Za-z0-9._-]+(?:\[[A-Za-z0-9._,-]+\])?)==([^\s#]+)$")


def _parse_python_requirements(req_path: Path, *, scope: str) -> list[dict[str, Any]]:
    components: list[dict[str, Any]] = []
    for raw_line in req_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("-r"):
            continue
        match = _REQ_RX.match(line)
        if not match:
            continue
        raw_name, version = match.group(1), match.group(2)
        base_name = raw_name.split("[", 1)[0].lower()
        components.append(
            {
                "type": "library",
                "name": base_name,
                "version": version,
                "scope": scope,
                "purl": f"pkg:pypi/{base_name}@{version}",
            }
        )
    return components


def _parse_npm_manifest(pkg_path: Path) -> list[dict[str, Any]]:
    data = json.loads(pkg_path.read_text(encoding="utf-8"))
    components: list[dict[str, Any]] = []
    for section, scope in (("dependencies", "required"), ("devDependencies", "optional")):
        deps = data.get(section, {})
        if not isinstance(deps, dict):
            continue
        for name, version in sorted(deps.items()):
            clean_ver = str(version).lstrip("^~")
            components.append(
                {
                    "type": "library",
                    "name": name,
                    "version": clean_ver,
                    "scope": scope,
                    "purl": f"pkg:npm/{name.replace('@', '%40')}@{clean_ver}",
                }
            )
    return components


def build_sbom_dict() -> dict[str, Any]:
    """Assemble deterministic CycloneDX 1.5 SBOM dictionary."""
    py_prod = _parse_python_requirements(
        _REPO_ROOT / "backend" / "requirements.txt", scope="required"
    )
    py_dev = _parse_python_requirements(
        _REPO_ROOT / "backend" / "requirements-dev.txt", scope="optional"
    )
    npm_deps = _parse_npm_manifest(_REPO_ROOT / "apps" / "web" / "package.json")

    dedup: dict[str, dict[str, Any]] = {}
    for comp in [*py_prod, *py_dev, *npm_deps]:
        dedup.setdefault(comp["purl"], comp)

    components = [dedup[k] for k in sorted(dedup)]
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "metadata": {
            "component": {
                "type": "application",
                "name": "freightops-ai",
                "version": "0.1.0",
                "description": "Multi-tenant FreightOps AI P0 synthetic MVP platform",
            }
        },
        "components": components,
    }


def main() -> int:
    out_path = _REPO_ROOT / "specs" / "sbom.cdx.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sbom = build_sbom_dict()
    out_path.write_text(json.dumps(sbom, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote CycloneDX SBOM ({len(sbom['components'])} components) to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
