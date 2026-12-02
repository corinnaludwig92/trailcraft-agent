terraform {
  required_version = ">= 1.6.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

# Enable core Google Cloud APIs required by TrailCraft AgentOps stack
resource "google_project_service" "required_apis" {
  for_each = toset([
    "aiplatform.googleapis.com",
    "run.googleapis.com",
    "artifactregistry.googleapis.com",
    "secretmanager.googleapis.com",
    "logging.googleapis.com",
    "cloudtrace.googleapis.com",
    "dlp.googleapis.com",
    "iam.googleapis.com",
  ])

  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# Artifact Registry repository for TrailCraft container images
resource "google_artifact_registry_repository" "trailcraft_repo" {
  location      = var.region
  repository_id = "${var.service_name}-images"
  description   = "Container registry for TrailCraft multi-agent runtime"
  format        = "DOCKER"

  depends_on = [google_project_service.required_apis]
}

# Staging GCS bucket for Vertex AI Agent Engine artifacts & session backups
resource "google_storage_bucket" "agent_artifacts" {
  name                        = "${var.project_id}-${var.service_name}-artifacts"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = var.environment != "prod"

  versioning {
    enabled = true
  }

  depends_on = [google_project_service.required_apis]
}

# Serverless Cloud Run deployment for TrailCraft Agent API / Playground
resource "google_cloud_run_v2_service" "trailcraft_runtime" {
  name     = "${var.service_name}-${var.environment}"
  location = var.region
  ingress  = "INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER"

  template {
    service_account = google_service_account.trailcraft_runtime.email

    scaling {
      min_instance_count = 0
      max_instance_count = var.max_instances
    }

    containers {
      image = var.container_image

      env {
        name  = "GOOGLE_GENAI_USE_VERTEXAI"
        value = "TRUE"
      }
      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      env {
        name  = "GOOGLE_CLOUD_LOCATION"
        value = var.region
      }
      env {
        name  = "TRAILCRAFT_FAST_MODEL"
        value = var.fast_model
      }
      env {
        name  = "TRAILCRAFT_REASONING_MODEL"
        value = var.reasoning_model
      }
      env {
        name  = "TRAILCRAFT_OTEL_EXPORTER"
        value = "otlp"
      }
      env {
        name  = "TRAILCRAFT_ENABLE_CLOUD_DLP"
        value = "TRUE"
      }
      env {
        name = "TRAILCRAFT_RUNTIME_SECRET"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.genai_api_key.secret_id
            version = "latest"
          }
        }
      }
    }
  }

  depends_on = [
    google_project_service.required_apis,
    google_secret_manager_secret_iam_member.runtime_secret_accessor,
  ]
}
