output "runtime_service_account_email" {
  description = "Least-privilege service account attached to the TrailCraft runtime."
  value       = google_service_account.trailcraft_runtime.email
}

output "artifact_registry_url" {
  description = "Artifact Registry Docker repository URL."
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.trailcraft_repo.repository_id}"
}

output "staging_bucket_name" {
  description = "GCS bucket for Agent Engine staging artifacts."
  value       = google_storage_bucket.agent_artifacts.name
}

output "cloud_run_service_uri" {
  description = "Deployed TrailCraft Cloud Run service URI."
  value       = google_cloud_run_v2_service.trailcraft_runtime.uri
}

output "secret_manager_secret_id" {
  description = "Secret Manager resource ID for runtime credentials."
  value       = google_secret_manager_secret.genai_api_key.id
}
