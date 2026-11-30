# Key Vault: seiful de secrete al proiectului.
#
# Parolele și cheile de care au nevoie serviciile stau aici, nu în fișiere
# și nu în obiecte Kubernetes scrise de mână. Podurile le primesc la pornire
# printr-o componentă a clusterului (activată în aks.tf), iar fiecare citire
# e făcută cu o identitate și rămâne în jurnalul seifului.

# Date despre cine rulează Terraform: organizația (tenant) și identitatea.
# Un bloc „data" nu creează nimic; doar citește ceva ce există deja.
data "azurerm_client_config" "current" {}

resource "azurerm_key_vault" "main" {
  # Unic în Azure; cel mult 24 de caractere.
  name                = "kv-licenta-${random_string.suffix.result}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  # Organizația ale cărei identități pot primi acces.
  tenant_id = data.azurerm_client_config.current.tenant_id
  sku_name  = "standard"

  # Drepturile se dau prin roluri Azure, la fel ca la celelalte resurse,
  # nu prin lista proprie de acces a seifului.
  rbac_authorization_enabled = true

  # Un seif șters rămâne recuperabil 7 zile (minimul). Protecția împotriva
  # ștergerii definitive e oprită, ca mediul să poată fi șters și refăcut
  # cu același nume.
  soft_delete_retention_days = 7
  purge_protection_enabled   = false
}

# Dreptul de a scrie secrete, pentru cine rulează Terraform. Fără el,
# resursa de mai jos nu ar putea pune parola în seif.
resource "azurerm_role_assignment" "kv_terraform" {
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = data.azurerm_client_config.current.object_id
}

# Parola bazei de date, copiată în seif din resursa care a generat-o
# (postgres.tf).
resource "azurerm_key_vault_secret" "postgres_password" {
  name         = "postgres-password"
  key_vault_id = azurerm_key_vault.main.id
  value        = random_password.postgres.result

  # Întâi dreptul de scriere, apoi secretul.
  depends_on = [azurerm_role_assignment.kv_terraform]
}
