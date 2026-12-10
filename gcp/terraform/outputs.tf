output "cloud_target" {
  value = "gcp"
}

output "gcp_project_id" {
  value = local.project_id
}

output "gcp_project_number" {
  value = data.google_project.current.number
}

output "gcp_region" {
  value = local.region
}

output "gcp_secrets_prefix" {
  value = "${local.name}-${random_string.suffix.result}"
}

output "gcp_openrouter_secret_id" {
  value = google_secret_manager_secret.openrouter.secret_id
}

output "gcp_openrouter_secret_name" {
  value = google_secret_manager_secret.openrouter.name
}

output "gcp_gcs_knowledge_bucket" {
  value = google_storage_bucket.knowledge.name
}

output "gcp_firestore_database" {
  value = google_firestore_database.kb.name
}

output "helm_values_snippet" {
  value = {
    cloudTarget = "gcp"
    gcp = {
      projectId       = local.project_id
      region          = local.region
      secretsPrefix   = "${local.name}-${random_string.suffix.result}"
      knowledgeBucket = google_storage_bucket.knowledge.name
      firestoreDb     = google_firestore_database.kb.name
    }
  }
}
