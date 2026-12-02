variable "project_id" {
  description = "Target Google Cloud project ID for deploying TrailCraft."
  type        = string
}

variable "region" {
  description = "Primary Google Cloud region."
  type        = string
  default     = "us-central1"
}

variable "environment" {
  description = "Deployment environment name (dev, staging, prod)."
  type        = string
  default     = "dev"

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be one of: dev, staging, prod."
  }
}

variable "service_name" {
  description = "Base name for TrailCraft cloud resources."
  type        = string
  default     = "trailcraft-agent"
}

variable "container_image" {
  description = "Container image URI built by CI/CD or Google Agents CLI."
  type        = string
  default     = "us-central1-docker.pkg.dev/PROJECT_ID/trailcraft-agent-images/trailcraft:latest"
}

variable "fast_model" {
  description = "Low-latency Gemini model for parallel recon, gear math, and compaction."
  type        = string
  default     = "gemini-2.5-flash"
}

variable "reasoning_model" {
  description = "High-reasoning Gemini model for coordinator and alpine safety auditor."
  type        = string
  default     = "gemini-2.5-pro"
}

variable "max_instances" {
  description = "Maximum Cloud Run autoscaling instance count."
  type        = number
  default     = 5
}
