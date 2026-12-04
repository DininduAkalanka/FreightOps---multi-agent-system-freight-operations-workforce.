# Zero raw secrets or credentials may appear in Terraform outputs (SEC-07, TC-33).

output "kms_key_arn" {
  description = "Customer-managed KMS key ARN."
  value       = aws_kms_key.platform.arn
}

output "quarantine_bucket_name" {
  description = "Private encrypted S3 bucket for quarantined inbound artifacts."
  value       = aws_s3_bucket.quarantine.id
}

output "ecr_repository_urls" {
  description = "Immutable ECR repository URLs per service."
  value       = { for k, repo in aws_ecr_repository.services : k => repo.repository_url }
}

output "rds_endpoint" {
  description = "Private VPC PostgreSQL 16 endpoint."
  value       = aws_db_instance.postgres.endpoint
  sensitive   = true
}

output "ecs_cluster_arn" {
  description = "ECS Fargate cluster ARN."
  value       = aws_ecs_cluster.main.arn
}
