# Stocarea documentelor și cozile de mesaje.
#
# Contul de stocare ține fișierele urcate de utilizatori (Blob Storage).
# Service Bus ține cozile prin care serviciul api le dă de lucru workerilor.
# La amândouă accesul se face doar cu identități Azure; cheile și parolele
# de acces sunt dezactivate.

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

# Service Bus: serviciul de cozi. „Namespace" e instanța, în care stau cozile.
resource "azurerm_servicebus_namespace" "main" {
  # Unic în Azure.
  name                = "sb-licenta-${random_string.suffix.result}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  # Nivelul de bază: cozi simple, plătite la numărul de operații.
  sku = "Basic"
  # Fără chei de acces; doar identități.
  local_auth_enabled = false
}

# Coada cu documentele urcate, care așteaptă extragerea textului.
resource "azurerm_servicebus_queue" "ingest" {
  name         = "ingest"
  namespace_id = azurerm_servicebus_namespace.main.id
  # Cât timp e rezervat un mesaj pentru workerul care l-a luat (5 minute,
  # maximul). Dacă workerul nu confirmă în acest timp, mesajul redevine
  # disponibil pentru altul.
  lock_duration = "PT5M"
  # După trei încercări eșuate, mesajul e mutat în coada de mesaje moarte
  # (dead-letter), unde așteaptă să fie cercetat.
  max_delivery_count = 3
}

# Coada cu documentele al căror text a fost extras și așteaptă indexarea.
resource "azurerm_servicebus_queue" "index" {
  name               = "index"
  namespace_id       = azurerm_servicebus_namespace.main.id
  lock_duration      = "PT5M"
  max_delivery_count = 3
}

# Coada cu lucrările de curățenie: ștergerea unui document sau a unei baze
# de cunoștințe, cu tot ce s-a creat din ele.
resource "azurerm_servicebus_queue" "maintenance" {
  name               = "maintenance"
  namespace_id       = azurerm_servicebus_namespace.main.id
  lock_duration      = "PT5M"
  max_delivery_count = 3
}
