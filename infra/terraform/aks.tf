# Clusterul Kubernetes din Azure (AKS).
#
# Planul de control (API server, scheduler) e ținut de Azure. Nodurile sunt
# mașini virtuale ale proiectului, grupate în node pool-uri: grupuri de
# mașini identice. Aici e descris clusterul cu primul lui node pool.

resource "azurerm_kubernetes_cluster" "main" {
  # Numele clusterului în Azure.
  name = "aks-licenta"
  # Grupul de resurse și regiunea sunt luate din resursa definită în main.tf.
  # Trimiterea îi spune lui Terraform și ordinea: întâi grupul, apoi clusterul.
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  # Prefixul din adresa publică a API server-ului, generată de Azure.
  dns_prefix = "licenta"
  # Nivelul planului de control. Free: fără cost și fără garanție de
  # disponibilitate, suficient pentru un proiect care nu rulează permanent.
  sku_tier = "Free"

  # Node pool-ul de sistem: nodurile pe care rulează serviciile aplicației
  # și componentele clusterului. Fiecare cluster are obligatoriu unul.
  default_node_pool {
    name = "system"
    # Tipul mașinii: 4 procesoare virtuale, 16 GB de memorie. Pe un nod stau
    # embed (până la 2 procesoare și ~3 GB), workerii, RabbitMQ, KEDA și
    # monitorizarea; pe 2 procesoare nu încap.
    vm_size = "Standard_D4s_v5"
    # Numărul de noduri crește și scade singur între cele două limite, după
    # câte poduri sunt de pus pe noduri.
    auto_scaling_enabled = true
    min_count            = 1
    max_count            = 2
    # Subrețeaua în care stau nodurile (network.tf).
    vnet_subnet_id = azurerm_subnet.aks.id
  }

  # Rețeaua podurilor. Nodurile primesc adrese din subrețeaua de mai sus;
  # podurile primesc adrese dintr-un spațiu separat, intern clusterului
  # (overlay), ca să nu consume adresele subrețelei.
  network_profile {
    network_plugin      = "azure"
    network_plugin_mode = "overlay"
    # Cilium pune în aplicare regulile NetworkPolicy din chart (fără el,
    # AKS le acceptă, dar nu le aplică). Se alege doar la crearea clusterului.
    network_data_plane = "cilium"
    network_policy     = "cilium"
  }

  # Cine creează node pool-urile. Manual: doar cele descrise în aceste
  # fișiere; clusterul nu își adaugă singur alte tipuri de mașini.
  node_provisioning_profile {
    mode = "Manual"
  }

  # Identitatea cu care clusterul cere resurse de la Azure în numele lui
  # (discuri, adrese IP). SystemAssigned: creată și ștearsă de Azure odată
  # cu clusterul, fără parolă de păstrat.
  identity {
    type = "SystemAssigned"
  }

  # Clusterul publică o adresă la care Azure poate verifica identitatea
  # podurilor. Pe ea se sprijină accesul fără parole al serviciilor la
  # resursele Azure.
  oidc_issuer_enabled       = true
  workload_identity_enabled = true

  # Componenta care aduce secretele din Key Vault în poduri, ca fișiere
  # montate la pornire. Verifică periodic dacă un secret s-a schimbat.
  key_vault_secrets_provider {
    secret_rotation_enabled = true
  }
}

# Al doilea node pool: o singură mașină, pentru modelul de limbaj.
# E resursă separată de cluster, ca să poată fi schimbată sau ștearsă fără
# a atinge clusterul.
resource "azurerm_kubernetes_cluster_node_pool" "llm" {
  name = "llm"
  # Clusterul căruia îi aparține.
  kubernetes_cluster_id = azurerm_kubernetes_cluster.main.id
  # Tipul mașinii vine dintr-o variabilă (variables.tf).
  vm_size = var.llm_vm_size
  # Aceeași subrețea ca nodurile de sistem.
  vnet_subnet_id = azurerm_subnet.aks.id

  # Între zero și o mașină: când niciun pod nu cere acest node pool, mașina
  # e oprită și nu costă.
  auto_scaling_enabled = true
  min_count            = 0
  max_count            = 1

  # Mașină „spot": capacitate nefolosită a centrului de date, la preț mult
  # redus. Azure o poate lua înapoi oricând, cu un preaviz scurt.
  priority = "Spot"
  # Ce se întâmplă cu mașina luată înapoi: e ștearsă, nu doar oprită.
  eviction_policy = "Delete"
  # Prețul maxim acceptat pe oră. -1: prețul curent, fără plafon propriu
  # (nu depășește niciodată prețul obișnuit al mașinii).
  spot_max_price = -1

  # Eticheta după care podul modelului își alege nodul (nodeSelector).
  node_labels = {
    "workload" = "llm"
  }
  # Semn care ține celelalte poduri departe de acest nod: aici ajunge doar
  # un pod care declară explicit că acceptă semnul (toleration).
  node_taints = ["workload=llm:NoSchedule"]
}

# Dreptul clusterului de a lucra în subrețeaua lui: fără el, clusterul nu
# poate lega acolo adrese și echilibrorul de trafic din fața serviciilor.
resource "azurerm_role_assignment" "aks_network" {
  # Unde e valabil dreptul: doar pe această subrețea.
  scope = azurerm_subnet.aks.id
  # Rolul, din lista de roluri predefinite ale Azure.
  role_definition_name = "Network Contributor"
  # Cui i se dă: identității create de Azure pentru cluster.
  principal_id = azurerm_kubernetes_cluster.main.identity[0].principal_id
}
