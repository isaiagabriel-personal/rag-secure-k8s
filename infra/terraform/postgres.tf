# Baza de date: PostgreSQL ca serviciu administrat de Azure (Flexible Server).
#
# Azure ține serverul, copiile de siguranță și actualizările; proiectul
# hotărăște mărimea, versiunea și cine are acces. Serverul nu are adresă
# publică: se ajunge la el doar din rețeaua privată (network.tf).

# Parola contului de administrator, generată de Terraform. Nu apare în
# niciun fișier din repo; e ținută în starea Terraform și copiată în
# Key Vault, de unde o citesc serviciile.
resource "random_password" "postgres" {
  length = 32
  # Fără caractere speciale: parola ajunge într-o adresă de conectare, unde
  # unele caractere ar trebui scrise altfel.
  special = false
}

resource "azurerm_postgresql_flexible_server" "main" {
  # Numele e parte din adresa serverului, deci trebuie să fie unic în Azure.
  name                = "psql-licenta-${random_string.suffix.result}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location

  # Versiunea de PostgreSQL.
  version = "16"
  # Mărimea serverului: B1ms, cea mai mică (1 procesor virtual, 2 GB).
  sku_name = "B_Standard_B1ms"
  # Spațiul pe disc, în MB (32 GB, minimul).
  storage_mb = 32768
  # Câte zile se păstrează copiile de siguranță automate (minimul).
  backup_retention_days = 7

  # Contul de administrator. Serviciile aplicației vor folosi un rol
  # separat, cu drepturi mai mici, creat de migrările bazei de date.
  administrator_login    = "pgadmin"
  administrator_password = random_password.postgres.result

  # Fără adresă publică: serverul e pus în subrețeaua lui și e trecut în
  # zona DNS privată.
  public_network_access_enabled = false
  delegated_subnet_id           = azurerm_subnet.postgres.id
  private_dns_zone_id           = azurerm_private_dns_zone.postgres.id

  # Trimiterile de mai sus nu ating legătura dintre zonă și rețea, deci
  # ordinea e cerută explicit: întâi legătura, apoi serverul.
  depends_on = [azurerm_private_dns_zone_virtual_network_link.postgres]
}

# Extensiile pe care serverul are voie să le activeze, despărțite prin virgulă.
# „vector" (pgvector) adaugă tipul de coloană pentru vectori și căutarea după
# apropiere; „unaccent" scoate diacriticele din cuvinte, pentru căutarea pe
# cuvinte. Amândouă sunt pornite de migrările serviciului api.
resource "azurerm_postgresql_flexible_server_configuration" "extensions" {
  name      = "azure.extensions"
  server_id = azurerm_postgresql_flexible_server.main.id
  value     = "VECTOR,UNACCENT"
}

# Baza de date a aplicației, în interiorul serverului.
resource "azurerm_postgresql_flexible_server_database" "rag" {
  name      = "rag"
  server_id = azurerm_postgresql_flexible_server.main.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}
