# FreightOps AI — Non-Applied Baseline Cloud Infrastructure (ADR-012, SEC-03/04/07, TC-33)
# DO NOT RUN `terraform apply` WITHOUT EXPLICIT HUMAN G2/G4 SIGN-OFF AND BUDGET APPROVAL.

locals {
  name_prefix = "freightops-${var.environment}"
}

# --- Customer-Managed KMS Key for RDS, S3, Secrets & CloudWatch ---
resource "aws_kms_key" "platform" {
  description             = "FreightOps ${var.environment} CMK for RDS, S3 quarantine/objects, and secrets"
  deletion_window_in_days = 30
  enable_key_rotation     = true
}

resource "aws_kms_alias" "platform" {
  name          = "alias/${local.name_prefix}-platform"
  target_key_id = aws_kms_key.platform.key_id
}

# --- Private Encrypted Quarantine & Object Storage (SEC-04, TC-33) ---
resource "aws_s3_bucket" "quarantine" {
  bucket = "${local.name_prefix}-quarantine-objects"
}

resource "aws_s3_bucket_public_access_block" "quarantine" {
  bucket                  = aws_s3_bucket.quarantine.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "quarantine" {
  bucket = aws_s3_bucket.quarantine.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "quarantine" {
  bucket = aws_s3_bucket.quarantine.id
  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.platform.arn
      sse_algorithm     = "aws:kms"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_policy" "quarantine_tls_only" {
  bucket = aws_s3_bucket.quarantine.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource = [
          aws_s3_bucket.quarantine.arn,
          "${aws_s3_bucket.quarantine.arn}/*"
        ]
        Condition = {
          Bool = { "aws:SecureTransport" = "false" }
        }
      }
    ]
  })
}

# --- Immutable Scanned Container Registries (SEC-11, NFR-13) ---
resource "aws_ecr_repository" "services" {
  for_each             = toset(["api", "worker", "web"])
  name                 = "${local.name_prefix}-${each.key}"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = aws_kms_key.platform.arn
  }
}

# --- Private Security Groups (Network Segmentation: ALB -> App -> DB/Redis) ---
resource "aws_security_group" "app_tasks" {
  name        = "${local.name_prefix}-ecs-tasks-sg"
  description = "ECS Fargate tasks ingress only from ALB; controlled outbound"
  vpc_id      = var.vpc_id

  ingress {
    from_port       = 8000
    to_port         = 8000
    protocol        = "tcp"
    security_groups = [var.alb_security_group_id]
  }

  ingress {
    from_port       = 3000
    to_port         = 3000
    protocol        = "tcp"
    security_groups = [var.alb_security_group_id]
  }
}

resource "aws_security_group" "rds_postgres" {
  name        = "${local.name_prefix}-rds-postgres-sg"
  description = "Allow PostgreSQL 5432 strictly from ECS Fargate app/migration tasks"
  vpc_id      = var.vpc_id

  ingress {
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.app_tasks.id]
  }
}

resource "aws_security_group" "redis" {
  name        = "${local.name_prefix}-redis-sg"
  description = "Allow Redis 6379 strictly from ECS Fargate app/worker tasks"
  vpc_id      = var.vpc_id

  ingress {
    from_port       = 6379
    to_port         = 6379
    protocol        = "tcp"
    security_groups = [aws_security_group.app_tasks.id]
  }
}

# --- Encrypted Private PostgreSQL 16 RDS Instance (SEC-02, SEC-03, NFR-04) ---
resource "aws_db_subnet_group" "postgres" {
  name       = "${local.name_prefix}-pg-subnets"
  subnet_ids = var.private_subnet_ids
}

resource "aws_db_instance" "postgres" {
  identifier                          = "${local.name_prefix}-postgres"
  engine                              = "postgres"
  engine_version                      = "16.4"
  instance_class                      = var.db_instance_class
  allocated_storage                   = 50
  max_allocated_storage               = 200
  db_name                             = "freightops"
  username                            = "freightops_owner"
  manage_master_user_password         = true
  master_user_secret_kms_key_id       = aws_kms_key.platform.arn
  publicly_accessible                 = false
  storage_encrypted                   = true
  kms_key_id                          = aws_kms_key.platform.arn
  db_subnet_group_name                = aws_db_subnet_group.postgres.name
  vpc_security_group_ids              = [aws_security_group.rds_postgres.id]
  backup_retention_period             = 7
  deletion_protection                 = true
  iam_database_authentication_enabled = true
  skip_final_snapshot                 = false
  final_snapshot_identifier           = "${local.name_prefix}-postgres-final"
}

# --- KMS-Encrypted Runtime Secret Placeholders (SEC-07) ---
resource "aws_secretsmanager_secret" "runtime_secrets" {
  for_each = toset([
    "app-db-url",
    "session-signing-key",
    "webhook-signing-secret",
    "model-gateway-api-key"
  ])
  name                    = "${local.name_prefix}/${each.key}"
  kms_key_id              = aws_kms_key.platform.arn
  recovery_window_in_days = 7
}

# --- Least-Privilege ECS Task Role & Cluster ---
resource "aws_ecs_cluster" "main" {
  name = "${local.name_prefix}-cluster"
  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

resource "aws_iam_role" "ecs_task_runtime" {
  name = "${local.name_prefix}-ecs-task-runtime"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Service = "ecs-tasks.amazonaws.com" }
        Action    = "sts:AssumeRole"
      }
    ]
  })
}

resource "aws_iam_role_policy" "ecs_task_least_privilege" {
  name = "${local.name_prefix}-ecs-task-policy"
  role = aws_iam_role.ecs_task_runtime.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = ["s3:GetObject", "s3:PutObject"]
        Resource = [
          "${aws_s3_bucket.quarantine.arn}/*"
        ]
      },
      {
        Effect   = "Allow"
        Action   = ["kms:Decrypt", "kms:GenerateDataKey"]
        Resource = [aws_kms_key.platform.arn]
      },
      {
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = [for s in aws_secretsmanager_secret.runtime_secrets : s.arn]
      }
    ]
  })
}

# --- Monthly Cloud Budget Guardrail ---
resource "aws_budgets_budget" "monthly_spend" {
  name         = "${local.name_prefix}-monthly-budget"
  budget_type  = "COST"
  limit_amount = var.monthly_cost_budget_usd
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
}
