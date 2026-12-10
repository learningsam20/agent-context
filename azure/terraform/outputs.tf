output "cloud_target" {
  value = "azure"
}

output "azure_tenant_id" {
  value = local.tenant_id
}

output "resource_group_name" {
  value = azurerm_resource_group.main.name
}

output "location" {
  value = azurerm_resource_group.main.location
}

output "azure_key_vault_url" {
  value = azurerm_key_vault.main.vault_uri
}

output "azure_key_vault_name" {
  value = azurerm_key_vault.main.name
}

output "azure_search_endpoint" {
  value = "https://${azurerm_search_service.main.name}.search.windows.net"
}

output "azure_search_name" {
  value = azurerm_search_service.main.name
}

output "azure_search_index" {
  value = var.search_index_name
}

output "azure_search_api_key" {
  value     = azurerm_search_service.main.primary_key
  sensitive = true
}

output "helm_values_snippet" {
  description = "Non-secret values for Helm -f override"
  value = {
    cloudTarget         = "azure"
    azureTenantId       = local.tenant_id
    azureKeyVaultUrl    = azurerm_key_vault.main.vault_uri
    azureKeyVaultName   = azurerm_key_vault.main.name
    azureSearchEndpoint = "https://${azurerm_search_service.main.name}.search.windows.net"
    azureSearchIndex    = var.search_index_name
  }
}
