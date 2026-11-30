# rag-secure-k8s

Asistent documentar bazat pe Retrieval-Augmented Generation (RAG), cu modele de
limbaj open-source rulate în cluster, pe Kubernetes. Lucrare de licență,
Universitatea Titu Maiorescu, Facultatea de Informatică.

Toate componentele AI rulează în cluster; aplicația nu trimite date către
servicii AI externe.

## Starea proiectului

| Componentă | Stare |
| --- | --- |
| `services/api` | serviciu FastAPI cu rutele de infrastructură (`/healthz`, `/readyz`, `/metrics`), teste, imagine Docker |
| `services/worker` | schelet al serviciului de procesare în fundal: buclă de lucru fără sarcini reale, rutele de infrastructură (`/healthz`, `/metrics`) pe portul 9000, teste, imagine Docker |
| `deploy/helm/rag` | chart Helm cu șabloanele pentru `api`: Deployment (probe, reguli de securitate, resurse), Service, regula de rutare (HTTPRoute), cererea de citire a metricilor (ServiceMonitor) și dashboard-ul Grafana (ConfigMap); pentru `worker`: Deployment (fără Service, fiindcă nu primește cereri) și cererea de citire a metricilor direct de la pod (PodMonitor) |
| `deploy/platform` | setările componentelor de platformă instalate în cluster: Traefik (proxy-ul invers de la intrare) și monitorizarea (Prometheus, Grafana) |
| `deploy/local`, `scripts/local-up.sh` | descrierea clusterului local (k3d) și scriptul care îl construiește de la zero |
| `.github/workflows/ci.yml` | pipeline: ruff și teste pentru fiecare serviciu, gitleaks pe tot istoricul, scanare Trivy, apoi publicarea imaginilor `rag-api` și `rag-worker` în ghcr.io (`linux/amd64` și `linux/arm64`), cu SHA-ul commit-ului ca tag |
| `.github/dependabot.yml` | Dependabot propune săptămânal actualizări pentru acțiunile GitHub, imaginile din Dockerfile, bibliotecile Python și verificările pre-commit |
| `services/web` | neimplementat |
| `infra/terraform` | infrastructura din Azure descrisă pentru Terraform și verificată cu `terraform validate`; nu a fost creată încă în Azure |
| `docs/uml` | diagramele UML ale sistemului (PlantUML) |

## Structura

```
services/
  api/            serviciul HTTP (FastAPI)
    app/          codul aplicației
    tests/        testele serviciului
    Dockerfile    imaginea, construită în două etape
  worker/         procesarea documentelor în fundal (aceeași structură ca api)
  web/            interfața
deploy/
  helm/rag/       chart Helm
    Chart.yaml    descrierea chart-ului
    values.yaml   valorile implicite
    templates/    șabloanele manifestelor Kubernetes
    dashboards/   descrierile dashboard-urilor Grafana (JSON)
  platform/       valorile chart-urilor de platformă (Traefik, monitorizare)
  local/          descrierea clusterului local, pentru k3d
scripts/          pornirea mediului local
Tiltfile          bucla rapidă de dezvoltare pe clusterul local (Tilt)
infra/terraform/  infrastructura din Azure
tests/            teste la nivel de sistem (atacuri, evaluare)
docs/             diagrame și decizii de arhitectură
```

## Serviciul `api`, local

Necesită [uv](https://docs.astral.sh/uv/) și Docker.

```
cd services/api
uv sync                  # instalează bibliotecile în .venv
uv run pytest            # rulează testele
uv run ruff check .      # verifică codul
uv run ruff format .     # formatează codul
```

Imaginea:

```
docker build -t rag-api:dev .
docker run --rm --read-only -p 127.0.0.1:8000:8000 rag-api:dev
curl http://127.0.0.1:8000/healthz
```

Containerul rulează ca utilizator fără drepturi de administrator (UID 10001) și
funcționează cu sistemul de fișiere doar pentru citire.

## Serviciul `worker`, local

Aceleași unelte și aceleași comenzi `uv` ca la `api`, rulate din
`services/worker`. Serviciul nu primește cereri de la utilizatori; portul 9000
servește doar starea lui (`/healthz`) și metricile (`/metrics`).

```
cd services/worker
uv sync                        # instalează bibliotecile în .venv
uv run pytest                  # rulează testele
uv run python -m app.main      # pornește serviciul; Ctrl+C îl oprește
```

Imaginea:

```
docker build -t rag-worker:dev .
docker run --rm --read-only -p 127.0.0.1:9000:9000 rag-worker:dev
curl http://127.0.0.1:9000/healthz
```

`/healthz` răspunde cu 200 cât timp bucla de lucru înaintează și cu 503 dacă
bucla nu a mai terminat niciun pas de 30 de secunde.

## Mediul local (k3d)

### Unelte necesare

Se instalează o singură dată, pe calculator. Versiunile sunt cele pe care a
fost probat proiectul (macOS, procesor arm64).

| Unealtă | Versiune | La ce folosește |
| --- | --- | --- |
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) | 29.1 | rulează containerele; nodurile clusterului local sunt containere |
| [k3d](https://k3d.io) | 5.9 | creează clusterul local |
| `kubectl` | 1.34 | clientul pentru cluster (vine și cu Docker Desktop) |
| [Helm](https://helm.sh) | 4.3 | instalează chart-urile |
| [uv](https://docs.astral.sh/uv/) | 0.13 | bibliotecile Python și testele serviciilor |
| `git` | | SHA-ul commit-ului e tag-ul imaginii |
| [Terraform](https://developer.hashicorp.com/terraform) | 1.17 | opțional local: verifică fișierele din `infra/terraform` |
| [Tilt](https://tilt.dev) | 0.37 | opțional: reconstruiește și reinstalează un serviciu la fiecare fișier salvat |

Cu Homebrew: `brew install k3d helm uv tilt`, plus Docker Desktop.

### Pornire

```
scripts/local-up.sh
```

Scriptul poate fi rulat de oricâte ori; face doar ce lipsește. În ordine:

1. verifică uneltele și că Docker rulează;
2. creează clusterul descris în `deploy/local/k3d-config.yaml` (un nod server,
   doi agenți și un registry local de imagini) sau îl pornește, dacă există;
3. instalează tipurile de obiecte ale standardului Gateway API;
4. instalează Traefik, cu valorile din `deploy/platform/traefik-values.yaml`;
5. instalează monitorizarea (chart-ul `kube-prometheus-stack`, release-ul
   `monitoring`), cu valorile din `deploy/platform/monitoring-values.yaml`;
6. instalează aplicația (chart-ul `deploy/helm/rag`, release-ul `rag`).

Monitorizarea vine înaintea aplicației: chart-ul ei aduce tipul de obiect
`ServiceMonitor`, pe care chart-ul aplicației îl folosește.

Imaginile serviciilor (`rag-api`, `rag-worker`) sunt descărcate din ghcr.io;
tag-ul e SHA-ul ultimului commit de pe `main` cunoscut local, același pentru
toate. Altă versiune: `IMAGE_TAG=<sha> scripts/local-up.sh`. Imaginile sunt
publice și au două variante, `linux/amd64` și `linux/arm64`; fiecare nod o ia
pe cea potrivită procesorului său.

Prima rulare descarcă zeci de imagini din mai multe registry-uri publice și
durează câteva minute; pe o rețea lentă, mai mult. Dacă scriptul se oprește
cu `context deadline exceeded`, descărcarea continuă în cluster și scriptul
poate fi rulat din nou.

### Adrese

| Adresă pe calculator | Unde duce |
| --- | --- |
| `127.0.0.1:6550` | API server-ul clusterului (folosit de `kubectl` și Helm) |
| `127.0.0.1:8080` | intrarea HTTP: Traefik, apoi serviciile aplicației |
| `127.0.0.1:5001` | registry-ul local de imagini (folosit de Tilt); nodurile îl văd ca `licenta-registry:5000` |

Toate sunt publicate doar pe adresa locală, nu și în rețea. Registry-ul nu
are autentificare. Portul 5000, obișnuit pentru un registry, e ocupat pe macOS
de sistem.

```
curl -i http://127.0.0.1:8080/api/test
```

Din exterior se ajunge doar la căile care încep cu `/api`. Până apar rutele
aplicației, răspunsul e un `404` în format JSON, dat de `api`. Rutele de
infrastructură (`/healthz`, `/readyz`, `/metrics`) nu au regulă de rutare și
primesc `404` direct de la Traefik.

### Dezvoltare cu Tilt

`scripts/local-up.sh` instalează imaginile publicate de pipeline. Pentru lucrul
la cod există o buclă mai scurtă, descrisă în `Tiltfile`:

```
tilt up        # pornește; spațiu deschide interfața, la http://localhost:10350
```

Cât rulează, Tilt urmărește `services/api` și `services/worker`. La fiecare
fișier salvat construiește imaginea serviciului pe calculator, o urcă în
registry-ul local și înlocuiește podurile, fără commit și fără pipeline.
Ctrl+C îl oprește; podurile rămân cu ultima imagine construită.

Imaginile construite așa nu trec prin teste și scanare și nu ajung în ghcr.io.
Tilt aplică obiectele chart-ului direct, fără Helm, deci release-ul `rag` nu
mai descrie ce rulează. Întoarcerea la versiunea publicată:

```
tilt down                # șterge obiectele aplicației
scripts/local-up.sh      # le instalează la loc, cu imaginile din ghcr.io
```

Tilt refuză să pornească dacă e conectat la alt cluster decât `k3d-licenta`.

### Oprire și ștergere

```
k3d cluster stop licenta      # oprește nodurile; datele rămân
k3d cluster start licenta     # le pornește la loc
k3d cluster delete licenta    # șterge clusterul cu totul, inclusiv registry-ul local
```

Clusterul se oprește înainte de închiderea Docker Desktop. Repornit doar de
Docker, nodul server poate rămâne fără API server; `stop` urmat de `start` îl
repară, fără pierdere de date.

Comenzi utile pentru chart:

```
helm lint deploy/helm/rag                  # verifică chart-ul
helm template rag deploy/helm/rag -n rag --set api.image.tag=test --set worker.image.tag=test   # afișează manifestele generate, fără să le trimită
helm history rag -n rag                    # reviziile instalării
helm rollback rag <revizie> -n rag         # revine la o revizie anterioară
```

### Metrici

Fiecare pod `api` își publică cifrele pe `/metrics`. Prometheus le citește din
30 în 30 de secunde, pe baza obiectului `ServiceMonitor` din chart. Paginile
Prometheus și Grafana nu sunt publicate prin Traefik; se ajunge la ele printr-un
tunel temporar:

```
kubectl port-forward service/monitoring-kube-prometheus-prometheus 9090:9090 -n monitoring
```

| Adresă | Ce arată |
| --- | --- |
| `http://127.0.0.1:9090/targets` | de la cine citește Prometheus și dacă reușește |
| `http://127.0.0.1:9090/query` | interogări, de exemplu `rate(http_requests_total{namespace="rag"}[2m])` |

Grafana, cu utilizatorul `admin` și parola generată la instalare:

```
kubectl get secret monitoring-grafana -n monitoring -o jsonpath="{.data.admin-password}" | base64 -d ; echo
kubectl port-forward service/monitoring-grafana 3000:80 -n monitoring
```

La `http://127.0.0.1:3000`, dashboard-ul serviciului se numește „RAG / api":
cereri pe secundă pe rută și stare, procesor și memorie pe pod. E descris în
`deploy/helm/rag/dashboards/api.json` și încărcat automat în Grafana, dintr-un
ConfigMap al chart-ului.

### Depanare

Un tunel temporar de pe laptop direct până la Service, ocolind Traefik:

```
kubectl port-forward service/api 8000:8000 -n rag
curl http://127.0.0.1:8000/healthz
```

Ce impune chart-ul containerului `api`:

- rulează ca utilizator neprivilegiat, cu sistem de fișiere doar pentru citire;
- fără capabilități Linux, fără escaladare de privilegii, cu filtrul seccomp implicit;
- fără tokenul contului de serviciu montat în pod;
- cereri și limite de procesor și memorie;
- probe de liveness (`/healthz`) și readiness (`/readyz`).

## Infrastructura din Azure (Terraform)

Resursele din Azure sunt descrise în `infra/terraform`, câte un fișier pe
subiect. Nimic din ele nu a fost creat încă; fișierele sunt verificate doar
ca formă.

| Fișier | Ce descrie |
| --- | --- |
| `main.tf` | versiunile cerute, provider-ele, grupul de resurse, sufixul numelor unice |
| `network.tf` | rețeaua privată, subrețelele clusterului și bazei de date, zona DNS privată |
| `aks.tf` | clusterul AKS: node pool-ul `system` (1–3 mașini) și node pool-ul `llm` (0–1 mașină cu placă grafică, spot) |
| `postgres.tf` | serverul PostgreSQL fără adresă publică, extensia `vector`, baza de date `rag` |
| `storage.tf` | contul de stocare pentru documente și cozile Service Bus (`ingest`, `index`, `maintenance`), fără chei de acces |
| `keyvault.tf` | seiful de secrete și parola bazei de date, generată de Terraform |
| `github.tf` | identitatea cu care pipeline-ul instalează în cluster, fără parolă (OIDC) |
| `variables.tf`, `outputs.tf` | valorile care se pot schimba la rulare și cele afișate după creare |

Verificare, fără cont Azure:

```
cd infra/terraform
terraform init       # descarcă provider-ele în .terraform/ (nu intră în repo)
terraform fmt        # aranjează fișierele după stilul standard
terraform validate   # verifică numele resurselor, câmpurile și trimiterile
```

`terraform validate` nu contactează Azure. Nu poate spune dacă regiunea are
tipurile de mașini cerute, dacă există cotă pentru ele sau dacă numele sunt
libere; acestea se află abia la `terraform plan`, cu un abonament.

`.terraform.lock.hcl` fixează versiunile exacte ale provider-elor și face
parte din repo. Starea Terraform (`terraform.tfstate`) conține parola bazei
de date și nu se comite niciodată.

