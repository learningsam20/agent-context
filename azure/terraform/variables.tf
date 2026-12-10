variable "prefix" {
  type        = string
  description = "Short name prefix for Azure resources"
  default     = "agentctx"
}

variable "location" {
  type        = string
  # Foundry Memory stores are NOT available in eastus. Prefer eastus2 (or
  # westus2 / northcentralus). Search/KV can share this region.
  # https://learn.microsoft.com/azure/foundry/agents/concepts/what-is-memory
  description = "Azure region (use a Memory-supported region, e.g. eastus2)"
  default     = "eastus2"
}

variable "tenant_id" {
  type        = string
  description = "Entra tenant ID (also AZURE_TENANT_ID). Leave empty to use az CLI default."
  default     = ""
}

variable "subscription_id" {
  type        = string
  description = "Azure subscription ID. Leave empty to use az CLI default."
  default     = ""
}

variable "search_sku" {
  type        = string
  description = "AI Search SKU — Foundry IQ needs Semantic Search (basic or higher; free SKU cannot run knowledge bases)"
  default     = "basic"
}

variable "search_index_name" {
  type        = string
  description = "Default search index name injected into the app"
  default     = "agent-context-chunks"
}

variable "tags" {
  type = map(string)
  default = {
    project = "agent-context"
    managed = "terraform"
  }
}
