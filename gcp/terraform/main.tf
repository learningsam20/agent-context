data "google_project" "current" {
  project_id = var.project_id
}

locals {
  name       = lower(replace(var.prefix, "_", ""))
  project_id = var.project_id
  region     = var.region
}

resource "random_string" "suffix" {
  length  = 4
  upper   = false
  special = false
}

resource "google_project_service" "apis" {
  for_each = toset([
    "aiplatform.googleapis.com",
    "discoveryengine.googleapis.com",
    "secretmanager.googleapis.com",
    "firestore.googleapis.com",
    "storage.googleapis.com",
    "iam.googleapis.com",
  ])
  project            = local.project_id
  service            = each.value
  disable_on_destroy = false
}

# --- Secret Manager (Azure Key Vault / AWS Secrets Manager analogue) ---
resource "google_secret_manager_secret" "openrouter" {
  secret_id = "${local.name}-${random_string.suffix.result}-OPENROUTER-API-KEY"
  project   = local.project_id
  labels    = var.labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_version" "openrouter" {
  secret      = google_secret_manager_secret.openrouter.id
  secret_data = "replace-me"

  lifecycle {
    ignore_changes = [secret_data]
  }
}

# --- Knowledge corpus bucket (Vertex Vector Search / RAG data source target) ---
resource "google_storage_bucket" "knowledge" {
  name                        = "${local.name}-${random_string.suffix.result}-knowledge"
  project                     = local.project_id
  location                    = local.region
  uniform_bucket_level_access = true
  force_destroy               = true
  labels                      = var.labels

  depends_on = [google_project_service.apis]
}

# --- Firestore (interim vector knowledge + optional fallback store) ---
# Native mode; one free DB per project named "(default)" when available.
resource "google_firestore_database" "kb" {
  project                 = local.project_id
  name                    = "(default)"
  location_id             = local.region
  type                    = "FIRESTORE_NATIVE"
  delete_protection_state = "DELETE_PROTECTION_DISABLED"
  deletion_policy         = "DELETE"

  depends_on = [google_project_service.apis]
}
