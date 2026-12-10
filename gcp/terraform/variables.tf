variable "project_id" {
  type        = string
  description = "GCP project id"
}

variable "region" {
  type        = string
  description = "Primary GCP region"
  default     = "us-central1"
}

variable "prefix" {
  type        = string
  description = "Short name prefix for GCP resources"
  default     = "agentctx"
}

variable "labels" {
  type = map(string)
  default = {
    project = "agent-context"
    managed = "terraform"
  }
}
