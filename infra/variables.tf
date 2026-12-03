variable "alarm_email" {
  description = "Optional email address subscribed to CloudWatch alarm notifications via SNS."
  type        = string
  default     = ""
  nullable    = false
}

variable "allowed_ingress_cidrs" {
  description = "CIDR blocks allowed to reach the Application Load Balancer over HTTPS (and HTTP redirect)."
  type        = list(string)
  nullable    = false

  validation {
    condition     = length(var.allowed_ingress_cidrs) > 0
    error_message = "At least one ingress CIDR block must be provided."
  }
}

variable "app_cpu" {
  description = "Fargate CPU units shared by the co-located Next.js frontend and Python BFF containers."
  type        = number
  default     = 512
  nullable    = false

  validation {
    condition     = contains([512, 1024, 2048, 4096], var.app_cpu)
    error_message = "app_cpu must be 512, 1024, 2048, or 4096."
  }
}

variable "app_desired_count" {
  description = "Desired number of running Fargate tasks."
  type        = number
  default     = 2
  nullable    = false

  validation {
    condition     = var.app_desired_count >= 1
    error_message = "app_desired_count must be at least 1."
  }
}

variable "app_max_count" {
  description = "Maximum number of Fargate tasks for CPU target-tracking autoscaling."
  type        = number
  default     = 4
  nullable    = false

  validation {
    condition     = var.app_max_count >= var.app_desired_count
    error_message = "app_max_count must be greater than or equal to app_desired_count."
  }
}

variable "app_memory" {
  description = "Fargate memory in MiB shared by the Next.js frontend and Python BFF containers."
  type        = number
  default     = 1024
  nullable    = false

  validation {
    condition     = var.app_memory >= 1024
    error_message = "app_memory must be at least 1024 MiB."
  }
}

variable "aws_region" {
  description = "AWS Region for deployment."
  type        = string
  default     = "ap-southeast-2"
  nullable    = false
}

variable "backend_image" {
  description = "Immutable container image URI for the Python FastAPI BFF (pinned by SHA tag or digest)."
  type        = string
  nullable    = false

  validation {
    condition     = !endswith(var.backend_image, ":latest") && length(trimspace(var.backend_image)) > 0
    error_message = "backend_image must be non-empty and must not use :latest."
  }
}

variable "certificate_arn" {
  description = "ACM certificate ARN attached to the HTTPS 443 listener on the ALB."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^arn:aws:acm:[a-z0-9-]+:[0-9]{12}:certificate/[a-zA-Z0-9-]+$", var.certificate_arn))
    error_message = "certificate_arn must be a valid ACM certificate ARN."
  }
}

variable "enable_mock_vendor" {
  description = "Deploy the internal-only Python mock vendor service for staging or demo environments."
  type        = bool
  default     = false
  nullable    = false
}

variable "environment" {
  description = "Deployment environment name."
  type        = string
  default     = "prod"
  nullable    = false

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be dev, staging, or prod."
  }
}

variable "frontend_image" {
  description = "Immutable container image URI for the Next.js frontend (pinned by SHA tag or digest)."
  type        = string
  nullable    = false

  validation {
    condition     = !endswith(var.frontend_image, ":latest") && length(trimspace(var.frontend_image)) > 0
    error_message = "frontend_image must be non-empty and must not use :latest."
  }
}

variable "image_credentials_secret_arn" {
  description = "Optional Secrets Manager ARN holding private registry pull credentials."
  type        = string
  default     = ""
  nullable    = false
}

variable "log_retention_days" {
  description = "CloudWatch Logs retention period in days."
  type        = number
  default     = 30
  nullable    = false

  validation {
    condition     = contains([7, 14, 30, 60, 90, 180, 365], var.log_retention_days)
    error_message = "log_retention_days must be one of 7, 14, 30, 60, 90, 180, or 365."
  }
}

variable "private_subnet_ids" {
  description = "Private subnet IDs across at least two Availability Zones for Fargate tasks."
  type        = list(string)
  nullable    = false

  validation {
    condition     = length(var.private_subnet_ids) >= 2
    error_message = "At least two private subnet IDs are required."
  }
}

variable "project_name" {
  description = "Short lowercase project slug used as a prefix for AWS resources."
  type        = string
  default     = "commission-quote-pynext"
  nullable    = false

  validation {
    condition     = can(regex("^[a-z0-9-]+$", var.project_name))
    error_message = "project_name must contain only lowercase letters, digits, and hyphens."
  }
}

variable "public_subnet_ids" {
  description = "Public subnet IDs across at least two Availability Zones for the ALB."
  type        = list(string)
  nullable    = false

  validation {
    condition     = length(var.public_subnet_ids) >= 2
    error_message = "At least two public subnet IDs are required."
  }
}

variable "vendor_base_url" {
  description = "HTTPS base URL of the external commission vendor API (ignored when enable_mock_vendor is true)."
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition     = var.enable_mock_vendor || startswith(var.vendor_base_url, "https://")
    error_message = "vendor_base_url must start with https:// when enable_mock_vendor is false."
  }
}

variable "vpc_id" {
  description = "Existing VPC ID where the ALB and ECS services run."
  type        = string
  nullable    = false

  validation {
    condition     = startswith(var.vpc_id, "vpc-")
    error_message = "vpc_id must start with vpc-."
  }
}
