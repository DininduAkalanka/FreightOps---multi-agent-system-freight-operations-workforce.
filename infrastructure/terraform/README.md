# Infrastructure (Terraform Baseline)

Non-applied AWS ECS Fargate + RDS PostgreSQL 16 + KMS-encrypted S3 + Secrets Manager + ECR infrastructure-as-code implementing `ADR-012` (`SEC-03`, `SEC-04`, `SEC-07`, `TC-33`).

> **Safety notice:** `human_gate_approval` defaults to `false` and no cloud credentials or state backend exist in this repository. Do **not** execute `terraform apply` without explicit human G2/G4 sign-off, budget confirmation, and configured encrypted remote state.

## Controls Enforced
- **Database Isolation (`SEC-02`, `SEC-03`):** Private-subnet RDS PostgreSQL 16 (`publicly_accessible = false`), KMS storage encryption, IAM DB auth, automated `7`-day backups, and `deletion_protection = true`.
- **Quarantine Object Security (`SEC-04`):** S3 Public Access Block (`all 4 flags = true`), KMS SSE-KMS encryption, bucket versioning, and `aws:SecureTransport = false` deny policy.
- **Container & Secret Hygiene (`SEC-07`, `SEC-11`):** Immutable ECR repositories with `scan_on_push = true`, KMS-encrypted Secrets Manager entries, least-privilege IAM task role, and zero plaintext credentials in `outputs.tf`.
