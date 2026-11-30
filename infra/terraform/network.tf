# Rețeaua privată a proiectului.
#
# O rețea virtuală (VNet) e o rețea izolată în Azure, cu adrese alese de noi.
# Resursele puse în ea se văd între ele pe adrese private; din internet nu
# se ajunge la ele decât prin ce e publicat explicit.
#
# Rețeaua există pentru baza de date: serverul PostgreSQL primește o adresă
# doar în această rețea, deci e accesibil doar din cluster.

resource "azurerm_virtual_network" "main" {
  name                = "vnet-licenta"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  # Spațiul de adrese al rețelei: 10.10.0.0 – 10.10.255.255. Ales să nu se
  # suprapună cu adresele interne implicite ale clusterului (10.0.0.0/16
  # pentru Service-uri, 10.244.0.0/16 pentru poduri).
  address_space = ["10.10.0.0/16"]
}

# Subrețeaua nodurilor clusterului: 1024 de adrese.
resource "azurerm_subnet" "aks" {
  name                 = "snet-aks"
  resource_group_name  = azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.main.name
  address_prefixes     = ["10.10.0.0/22"]
}

# Subrețeaua bazei de date: 16 adrese, rezervate serviciului PostgreSQL.
resource "azurerm_subnet" "postgres" {
  name                 = "snet-postgres"
  resource_group_name  = azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.main.name
  address_prefixes     = ["10.10.4.0/28"]

  # Delegarea: subrețeaua e dată în folosința exclusivă a serviciului
  # PostgreSQL, care își pune singur serverul în ea. Nimic altceva nu poate
  # fi creat aici.
  delegation {
    name = "postgres"
    service_delegation {
      name    = "Microsoft.DBforPostgreSQL/flexibleServers"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

# Zonă DNS privată: agenda de nume a rețelei. În ea Azure trece numele
# serverului PostgreSQL și adresa lui privată, ca podurile să se conecteze
# după nume, nu după adresă. Numele zonei trebuie să se termine în
# .postgres.database.azure.com.
resource "azurerm_private_dns_zone" "postgres" {
  name                = "licenta.postgres.database.azure.com"
  resource_group_name = azurerm_resource_group.main.name
}

# Legătura dintre agendă și rețea: fără ea, resursele din rețea nu
# consultă această zonă.
resource "azurerm_private_dns_zone_virtual_network_link" "postgres" {
  name                = "postgres"
  private_dns_zone_id = azurerm_private_dns_zone.postgres.id
  virtual_network_id  = azurerm_virtual_network.main.id
}
