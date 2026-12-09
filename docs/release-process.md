# Release Process & Container Supply Chain

**Scope:** How FreightOps AI turns a reviewed commit on `main` into immutable, attested container images and a versioned GitHub release. This process **builds and records** artifacts only; it does **not** deploy. Staging and production remain closed until the human release gates (`G2`–`G4`) are signed off.

---

## 1. Principles

| Principle | Implementation |
|---|---|
| **Build once, promote by digest** | Each commit on `main` is built exactly once. Releases add a version tag to the *same* `sha256` digest; nothing is rebuilt per environment. |
| **Only verified code is published** | Images are built only after the full `CI` workflow succeeds on a push to `main` (`workflow_run`). |
| **Provenance & SBOM** | BuildKit SBOM + `mode=max` provenance, plus a keyless Sigstore build-provenance attestation (`actions/attest-build-provenance`). |
| **Vulnerability gate** | Trivy scans the pushed digest (`CRITICAL,HIGH`, `ignore-unfixed`) at publish time; promotion re-verifies attestations. |
| **Immutable references** | `ghcr.io/<owner>/freightops-{api,worker,web}:sha-<commit>` and `:vX.Y.Z`. No floating `latest` tag. |
| **Pinned toolchain** | Every third-party action is pinned to a full commit SHA; base images are pinned by digest. |

## 2. Flow

```mermaid
flowchart LR
  PR[Pull request] -->|CI + CodeQL green, reviewed| Main[merge to main]
  Main --> CI[CI workflow on main]
  CI -->|success| Publish["Release / publish\nbuild + push sha-commit\nSBOM, provenance, attestation, Trivy"]
  Tag["git tag vX.Y.Z on main"] --> Promote["Release / promote\nsemver + on-main + version gate\nverify attestation, retag same digest"]
  Publish --> Promote
  Promote --> Rel[GitHub pre-release\ncommit + image digests]
  Rel -.human G2-G4 approval.-> Deploy[(Staging / production\nnot automated)]
```

## 3. Cutting a release

1. Bump the version consistently in `backend/pyproject.toml`, `apps/web/package.json` and `backend/app/core/config.py` (`app_version`) via a normal PR. The promote job fails on any mismatch.
2. After the PR merges, wait for **CI** and then **Release / publish** to succeed for the merge commit.
3. Tag that commit and push the tag:
   ```bash
   git checkout main && git pull --ff-only
   git tag -a vX.Y.Z -m "FreightOps AI vX.Y.Z"
   git push origin vX.Y.Z
   ```
4. **Release / promote** verifies the tag, attestation and digests, adds `:vX.Y.Z` to the existing images, and creates a GitHub **pre-release** listing the commit and digests.

## 4. Verifying an image

```bash
gh attestation verify oci://ghcr.io/<owner>/freightops-api@sha256:<digest> --repo <owner>/<repo>
docker buildx imagetools inspect ghcr.io/<owner>/freightops-api:vX.Y.Z
```

## 5. Rollback

Roll back by redeploying the previous release's **digest** (never a mutable tag). Schema changes follow expand/contract and prefer roll-forward; destructive migrations are never run automatically (see release management policy).

## 6. Boundaries

- No deployment, cloud credentials or paid resources are used by this workflow.
- A release tag records an engineering baseline; it is **not** evidence of `G1`–`G4` sign-off.
- Mock adapters remain the default and P1/P2 capability flags remain disabled by default in published images.
