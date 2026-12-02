# Least-privilege IAM service account for TrailCraft Agent Runtime
resource "google_service_account" "trailcraft_runtime" {
  account_id   = "${var.service_name}-${var.environment}-sa"
  display_name = "TrailCraft Agent Runtime (${var.environment})"
  description  = "Least-privilege runtime identity for TrailCraft ADK multi-agent service."
}

locals {
  runtime_roles = [
    "roles/aiplatform.user",
    "roles/logging.logWriter",
    "roles/cloudtrace.agent",
    "roles/dlp.user",
  ]
}

resource "google_project_iam_member" "runtime_least_privilege" {
  for_each = toset(local.runtime_roles)

  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.trailcraft_runtime.email}"
}

resource "google_storage_bucket_iam_member" "artifacts_object_admin" {
  bucket = google_storage_bucket.agent_artifacts.name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${google_service_account.trailcraft_runtime.email}"
}
