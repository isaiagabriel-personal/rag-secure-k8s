# Variabilele proiectului: valorile care se pot schimba de la o rulare la
# alta fără a modifica fișierele cu resurse.
#
# O variabilă se folosește în celelalte fișiere ca var.<nume>. Valoarea
# implicită (default) se poate înlocui la rulare:
#   terraform plan -var "llm_vm_size=Standard_D4s_v5"

variable "llm_vm_size" {
  description = "Tipul mașinii din node pool-ul pe care rulează modelul de limbaj."
  type        = string
  # Mașină cu o placă grafică NVIDIA T4. Azure o dă doar după aprobarea unei
  # cote; până atunci node pool-ul poate fi creat cu o mașină fără placă
  # grafică (Standard_D4s_v5), pe care modelul rulează mult mai încet.
  default = "Standard_NC4as_T4_v3"
}

variable "github_repository" {
  description = "Repo-ul GitHub al cărui pipeline are voie să instaleze în cluster, în forma cont/repo."
  type        = string
  default     = "isaiagabriel-personal/rag-secure-k8s"
}
