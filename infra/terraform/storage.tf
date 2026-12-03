# Stocarea documentelor.
#
# Contul de stocare ține fișierele urcate de utilizatori (Blob Storage).
# Accesul se face doar cu identități Azure; cheile de acces sunt dezactivate.
#
# Cozile de mesaje nu sunt resurse Azure: sunt ținute de RabbitMQ, care
# rulează în cluster și e descris în chart-ul aplicației (deploy/helm/rag).

resource "azurerm_storage_account" "main" {
  # Unic în Azure; doar litere mici și cifre, cel mult 24 de caractere.
  name                = "stlicenta${random_string.suffix.result}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location

  # Discuri obișnuite, cu trei copii în același centru de date (LRS):
  # varianta cea mai ieftină.
  account_tier             = "Standard"
  account_replication_type = "LRS"

  # Refuză conexiunile cu versiuni vechi de TLS.
  min_tls_version = "TLS1_2"
  # Niciun fișier nu poate fi făcut public, nici din greșeală: accesul
  # anonim e oprit la nivelul întregului cont.
  allow_nested_items_to_be_public = false
  # Cheile contului (parole care dau acces la tot) sunt dezactivate; rămâne
  # doar accesul cu identități, fiecare cu drepturile ei.
  shared_access_key_enabled = false
}

# Containerul: dosarul din contul de stocare în care stau documentele.
resource "azurerm_storage_container" "documents" {
  name                  = "documents"
  storage_account_id    = azurerm_storage_account.main.id
  container_access_type = "private"
}
