# Valorile afișate de Terraform după creare: cele de care e nevoie în afara
# lui, la configurarea pipeline-ului și a chart-ului Helm. Niciuna nu e
# secretă.

output "resource_group" {
  description = "Grupul de resurse."
  value       = azurerm_resource_group.main.name
}

output "aks_name" {
  description = "Numele clusterului, pentru az aks get-credentials."
  value       = azurerm_kubernetes_cluster.main.name
}

output "github_client_id" {
  description = "Identificatorul identității folosite de pipeline la autentificare."
  value       = azurerm_user_assigned_identity.github.client_id
}

output "key_vault_name" {
  description = "Numele seifului de secrete."
  value       = azurerm_key_vault.main.name
}

output "postgres_host" {
  description = "Adresa serverului PostgreSQL, valabilă doar din rețeaua privată."
  value       = azurerm_postgresql_flexible_server.main.fqdn
}
