variable "aws_region" {
  description = "Approved AWS deployment region (candidate only until G2/G4 residency sign-off)."
  type        = string
  default     = "ap-southeast-1"
}

variable "environment" {
  description = "Deployment environment (strictly staging or production)."
  type        = string

  validation {
    condition     = contains(["staging", "production"], var.environment)
    error_message = "environment must be 'staging' or 'production'."
  }
}

variable "human_gate_approval" {
  description = "Must be explicitly set true only after G2/G4 CTO & Security sign-off."
  type        = bool
  default     = false

  validation {
    condition     = var.human_gate_approval == true
    error_message = "Cloud provisioning blocked until human G2/G4 gate approval is granted."
  }
}

variable "vpc_id" {
  description = "Existing VPC ID for private ECS, RDS PostgreSQL 16, and Redis deployment."
  type        = string
}

variable "private_subnet_ids" {
  description = "Private subnet IDs across >=2 AZs for ECS tasks, RDS, and Redis (no public IP)."
  type        = list(string)

  validation {
    condition     = length(var.private_subnet_ids) >= 2
    error_message = "Provide at least 2 private subnets across availability zones."
  }
}

variable "alb_security_group_id" {
  description = "Edge ALB security group allowed to reach web (3000) and api (8000)."
  type        = string
}

variable "api_image_digest_uri" {
  description = "Immutable ECR digest reference for verified freightops-api image."
  type        = string
}

variable "worker_image_digest_uri" {
  description = "Immutable ECR digest reference for verified freightops-worker image."
  type        = string
}

variable "web_image_digest_uri" {
  description = "Immutable ECR digest reference for verified freightops-web image."
  type        = string
}

variable "db_instance_class" {
  description = "RDS PostgreSQL 16 instance class."
  type        = string
  default     = "db.t4g.medium"
}

variable "monthly_cost_budget_usd" {
  description = "Monthly AWS cost budget alert threshold in USD."
  type        = string
  default     = "400"
}
