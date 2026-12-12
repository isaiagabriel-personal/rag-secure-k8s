# Infrastructura din Azure a proiectului, descrisă pentru Terraform.
#
# Terraform citește toate fișierele .tf din acest dosar și cere de la Azure
# resursele descrise în ele. Fișierele spun ce trebuie să existe, nu pașii
# prin care se ajunge acolo; ordinea creării o deduce Terraform din
# trimiterile dintre resurse.
#
# Verificare, fără cont Azure (din acest dosar):
#   terraform init       descarcă provider-ul
#   terraform fmt        aranjează fișierele după stilul standard
#   terraform validate   verifică numele, tipurile și trimiterile
# Crearea resurselor (terraform plan, terraform apply) cere un abonament Azure.

# Ce îi trebuie proiectului ca să poată fi citit.
terraform {
  # Versiunea minimă de Terraform.
  required_version = ">= 1.17"

  # Provider-ele: modulele prin care Terraform vorbește cu un serviciu.
  required_providers {
    # azurerm e provider-ul pentru Azure, publicat de HashiCorp.
    azurerm = {
      source = "hashicorp/azurerm"
      # „~> 5.15" înseamnă 5.15 sau mai nou, dar sub 6.0. Versiunea exactă
      # folosită e notată în .terraform.lock.hcl, la terraform init.
      version = "~> 5.15"
    }
    # random generează valori întâmplătoare (un sufix de nume, o parolă) și
    # le ține minte, ca să rămână aceleași de la o rulare la alta.
    random = {
      source  = "hashicorp/random"
      version = "~> 3.7"
    }
  }
}

# Setările provider-ului. Blocul features e obligatoriu, chiar și gol;
# în el se pot schimba comportamente implicite ale provider-ului.
provider "azurerm" {
  features {}
  # Provider-ul lucrează cu contul de stocare prin identitatea celui care
  # rulează Terraform, nu prin cheile contului (care sunt dezactivate).
  storage_use_azuread = true
}

# Grupul de resurse: dosarul din Azure în care stau toate resursele
# proiectului. Ștergerea lui șterge tot ce conține.
resource "azurerm_resource_group" "main" {
  # Numele din Azure.
  name = "rg-licenta"
  # Regiunea, adică centrul de date. swedencentral e în Suedia, aleasă pe
  # 12.12.2026 pentru preț (nodul D4s_v5 și GPU-ul T4 sunt mai ieftine decât
  # în westeurope); rămâne doar dacă acolo e aprobată cota de GPU.
  location = "swedencentral"
}

# Sufix întâmplător pentru numele care trebuie să fie unice în tot Azure,
# nu doar în acest abonament: contul de stocare, serverul PostgreSQL,
# Key Vault. Se generează o dată și rămâne același.
resource "random_string" "suffix" {
  length  = 6
  upper   = false
  special = false
}
