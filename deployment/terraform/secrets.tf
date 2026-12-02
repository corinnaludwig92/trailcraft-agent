# Google Cloud Secret Manager secret container (secret values are populated out-of-band, never in Terraform state/code)
resource "google_secret_manager_secret" "genai_api_key" {
  secret_id = "${var.service_name}-${var.environment}-genai-api-key"

  replication {
    auto {}
  }

  labels = {
    app         = var.service_name
    environment = var.environment
    managed_by  = "terraform"
  }

  depends_on = [google_project_service.required_apis]
}

# Grant only the runtime service account accessor permissions on this specific secret
resource "google_secret_manager_secret_iam_member" "runtime_secret_accessor" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.genai_api_key.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.trailcraft_runtime.email}"
}
