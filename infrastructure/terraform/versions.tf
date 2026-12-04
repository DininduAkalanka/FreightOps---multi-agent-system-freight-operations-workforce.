terraform {
  required_version = ">= 1.8.0, < 2.0.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.70"
    }
  }

  # Remote encrypted backend must be configured explicitly per approved environment
  # during G2/G4 human-gated provisioning (never committed with live bucket/account values):
  # backend "s3" {
  #   bucket         = "<approved-tf-state-bucket>"
  #   key            = "freightops/<env>/terraform.tfstate"
  #   region         = "<approved-region>"
  #   encrypt        = true
  #   kms_key_id     = "<approved-kms-key-arn>"
  #   dynamodb_table = "<approved-tf-lock-table>"
  # }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Product     = "FreightOps-AI"
      Environment = var.environment
      ManagedBy   = "Terraform-Reviewed-Baseline"
      PhaseScope  = "P0-Human-Approval-Required"
    }
  }
}
