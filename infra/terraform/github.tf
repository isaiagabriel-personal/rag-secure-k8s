# Identitatea cu care pipeline-ul din GitHub Actions instalează în cluster.
#
# Pipeline-ul nu ține nicio parolă sau cheie a Azure. La fiecare rulare,
# GitHub îi dă un bilet semnat care spune din ce repo și de pe ce ramură
# vine. Azure verifică semnătura și, dacă biletul se potrivește cu regula
# de mai jos, îi dă pipeline-ului un token valabil câteva minute. Mecanismul
# se numește OIDC (OpenID Connect).

# Identitatea: un cont fără parolă, care există doar ca să primească drepturi.
resource "azurerm_user_assigned_identity" "github" {
  name                = "id-licenta-github"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
}

# Regula de încredere: ce bilete sunt acceptate pentru această identitate.
resource "azurerm_federated_identity_credential" "github_main" {
  name                      = "github-main"
  user_assigned_identity_id = azurerm_user_assigned_identity.github.id
  # Cine semnează biletele: serviciul de identitate al GitHub Actions.
  issuer = "https://token.actions.githubusercontent.com"
  # Pentru cine e emis biletul; valoarea e cea cerută de Azure.
  audience = ["api://AzureADTokenExchange"]
  # De unde trebuie să vină rularea: acest repo, ramura main. O rulare din
  # alt repo, de pe altă ramură sau dintr-un pull request are alt subiect
  # și e refuzată.
  subject = "repo:${var.github_repository}:ref:refs/heads/main"
}

# Dreptul identității: să ceară datele de conectare la cluster. Cu ele
# pipeline-ul rulează helm upgrade.
resource "azurerm_role_assignment" "github_aks" {
  scope                = azurerm_kubernetes_cluster.main.id
  role_definition_name = "Azure Kubernetes Service Cluster User Role"
  principal_id         = azurerm_user_assigned_identity.github.principal_id
}
