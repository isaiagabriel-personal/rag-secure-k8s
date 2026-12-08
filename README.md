# rag-secure-k8s

Asistent documentar: urci documente PDF, pui întrebări și primești răspunsuri
construite doar din documentele tale, cu trimitere la sursă. Tehnica se numește
Retrieval-Augmented Generation (RAG). Modelul de limbaj este open-source și
rulează în același cluster Kubernetes ca restul aplicației; nicio dată nu
pleacă spre servicii AI externe.

Proiectul este o lucrare de licență (Universitatea Titu Maiorescu, Facultatea
de Informatică) despre construirea și securizarea unui asemenea sistem.

## Stadiul

Proiectul e în lucru. Astăzi repo-ul pornește, pe un calculator, un cluster
Kubernetes local cu infrastructura aplicației: baza de date cu schema ei,
stocarea de fișiere, coada de mesaje, monitorizarea și scheletele serviciilor.
Urcarea documentelor, căutarea, răspunsurile și interfața web nu sunt scrise
încă.

| Componentă | Rol | Stadiu |
| --- | --- | --- |
| `api` | serviciul HTTP al aplicației | pornește; are rutele de stare și metrici, crearea de conturi de către administrator, autentificarea (token de acces, plus token de reîmprospătare într-un cookie), reîmprospătarea, ieșirea, ruta protejată `/api/auth/me`, comanda care creează contul de administrator, crearea unei baze de cunoștințe, adăugarea de membri în ea, încărcarea unui document PDF într-o bază (fișierul ajunge în stocare, iar un mesaj în coada `ingest`) și citirea stării unui document |
| `worker` | prelucrarea documentelor în fundal | ia mesajele din coada `ingest` și le confirmă; nu prelucrează încă documentele |
| `web` | interfața | nescrisă |
| PostgreSQL + pgvector | datele, căutarea pe cuvinte și pe vectori | rulează; schema e creată prin migrări |
| stocarea de fișiere | documentele urcate | rulează (Azurite local, Azure Blob Storage în Azure) |
| RabbitMQ | coada prin care `api` dă de lucru workerilor | rulează; `api` pune un mesaj în `ingest` la fiecare document încărcat, iar `worker` îl ia de acolo |
| modelul de limbaj | răspunsurile | neinstalat în cluster |
| infrastructura Azure | cluster AKS, bază de date, stocare, secrete | descrisă în Terraform, necreată |

## Pornire rapidă

Ai nevoie de:

| Unealtă | Versiune probată | La ce folosește |
| --- | --- | --- |
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) | 29.1 | rulează containerele; nodurile clusterului local sunt containere |
| [k3d](https://k3d.io) | 5.9 | creează clusterul local |
| `kubectl` | 1.34 | clientul pentru cluster |
| [Helm](https://helm.sh) | 4.3 | instalează aplicația în cluster |
| `git`, `openssl` | | tag-ul imaginilor; generarea parolelor locale |

Pe macOS, cu Homebrew: `brew install k3d helm`, plus Docker Desktop pornit.
Proiectul a fost probat pe macOS cu procesor arm64.

```
git clone https://github.com/isaiagabriel-personal/rag-secure-k8s.git
cd rag-secure-k8s
scripts/local-up.sh
```

Scriptul creează clusterul și instalează totul. Prima rulare descarcă multe
imagini și durează câteva minute. Poate fi rulat de oricâte ori: face doar ce
lipsește și păstrează parolele deja generate. Dacă se oprește cu
`context deadline exceeded`, imaginile încă se descarcă; rulează-l din nou.

Verificare:

```
kubectl --context k3d-licenta -n rag get pods
curl -i http://127.0.0.1:8080/api/test
```

Podurile `api`, `worker`, `postgres-0`, `azurite-0` și `rabbitmq-0` trebuie să
fie `Running`. `curl` primește un `404` în format JSON de la `api`: e răspunsul
corect cât timp aplicația nu are încă rute proprii.

Oprire și ștergere:

```
k3d cluster stop licenta      # oprește clusterul; datele rămân
k3d cluster start licenta     # îl pornește la loc
k3d cluster delete licenta    # șterge tot, inclusiv datele și parolele
```

Oprește clusterul înainte să închizi Docker Desktop.

## Ce rulează după pornire

Toate sunt în namespace-ul `rag`, în afară de Traefik și de monitorizare.

| Ce | Adresa în cluster | Date de conectare |
| --- | --- | --- |
| `api` | `api:8000`; din afară, `http://127.0.0.1:8080/api/...` | |
| PostgreSQL 16 cu pgvector | `postgres:5432`, baza `rag` | administrator `postgres`, parola în Secretul `postgres`; `api` se conectează ca `app_user`, parola în Secretul `postgres-app-user`; pentru `worker` există rolul `app_worker`, cu drepturi doar pe tabelele prelucrării, parola în Secretul `postgres-app-worker` |
| Azurite (stocare de fișiere) | `azurite:10000` | cont `raglocal`; Secretul `azurite`, din care `api` își citește textul de conectare; fișierele stau în containerul `documents` |
| RabbitMQ | `rabbitmq:5672`; pagina de administrare pe `15672` | utilizator `rag`; parola în Secretul `rabbitmq` |
| Traefik | intrarea HTTP în cluster, `127.0.0.1:8080` | limitează cererile spre `/api/auth` (cifrele: `api.authRateLimit` în `values.yaml`); peste limită răspunde `429` |
| Prometheus, Grafana | namespace-ul `monitoring` | |

Parolele sunt generate aleator la prima pornire și există doar în cluster.
Doar intrarea HTTP e publicată pe calculator, și numai pe adresa locală. La
celelalte se ajunge printr-un tunel temporar, care există cât rulează comanda:

```
# baza de date, pe 127.0.0.1:15432
kubectl --context k3d-licenta -n rag port-forward svc/postgres 15432:5432

# pagina de administrare RabbitMQ, pe http://127.0.0.1:15672
kubectl --context k3d-licenta -n rag port-forward svc/rabbitmq 15672:15672

# Grafana, pe http://127.0.0.1:3000 (utilizator admin)
kubectl --context k3d-licenta -n monitoring port-forward svc/monitoring-grafana 3000:80
```

O parolă se citește din Secretul ei. Exemplu pentru baza de date (pe macOS,
adaugă `| pbcopy` ca să ajungă în clipboard în loc de ecran):

```
kubectl --context k3d-licenta -n rag get secret postgres -o jsonpath='{.data.password}' | base64 -d
```

Pentru RabbitMQ se schimbă numele Secretului în `rabbitmq`. Parola Grafana e în
Secretul `monitoring-grafana` din namespace-ul `monitoring`, cheia
`admin-password`.

## Dezvoltare

Serviciile sunt scrise în Python și folosesc [uv](https://docs.astral.sh/uv/)
(probat cu 0.13). Aceleași comenzi merg în `services/api` și în
`services/worker`:

```
cd services/api
uv sync                  # instalează bibliotecile în .venv
uv run ruff check .      # verifică codul
uv run ruff format .     # formatează codul
```

Testele au nevoie de o bază de date, deci se rulează cu câte un script pentru
fiecare serviciu, din rădăcina repo-ului. Scriptul pornește un container
PostgreSQL gol (Docker trebuie să ruleze), aplică migrările, rulează testele
și șterge containerul. Prima rulare descarcă imaginea bazei de date
(aproximativ 670 MB); următoarele durează câteva secunde.

```
scripts/test-api.sh                       # toate testele serviciului api
scripts/test-api.sh tests/test_auth.py    # un singur fișier
scripts/test-worker.sh                    # toate testele serviciului worker
```

Testele workerului citesc și o pagină scanată, deci cer pe mașină programele
`pdftoppm` (din Poppler) și `tesseract`, cu modelul pentru română. Pe macOS:
`brew install poppler tesseract tesseract-lang`. Pe Debian sau Ubuntu:
`sudo apt-get install poppler-utils tesseract-ocr tesseract-ocr-ron`.

### Schimbări în cod, fără commit

`scripts/local-up.sh` instalează imaginile publicate de pipeline pentru ultimul
commit de pe `main`. Pentru lucrul la cod există [Tilt](https://tilt.dev)
(probat cu 0.37): la fiecare fișier salvat reconstruiește imaginea serviciului
și o pune în cluster.

```
tilt up                  # pornește; Ctrl+C îl oprește
tilt down                # șterge aplicația din cluster
scripts/local-up.sh      # o instalează la loc, din imaginile publicate
```

Tilt lucrează doar pe clusterul `k3d-licenta`.

### Contul de administrator

Nicio rută nu poate face un cont administrator. Contul se creează cu o
comandă rulată în podul `api`, de cine are acces la cluster; parola e
cerută la tastatură:

```
kubectl -n rag exec -it deploy/api -- \
  /app/.venv/bin/python -m app.create_admin adresa@exemplu.ro "Nume afișat"
```

Dacă adresa are deja cont, comanda nu schimbă nimic și spune asta.

Celelalte conturi le creează administratorul, cu tokenul lui de acces, prin
`POST /api/auth/register`. Fără acest token nu se poate crea niciun cont.

### Schema bazei de date

Tabelele sunt create doar prin migrări: fișiere SQL numerotate, în
`services/api/migrations/versions/`, aplicate în ordine de
[Alembic](https://alembic.sqlalchemy.org). În cluster, migrările rulează
singure înaintea fiecărei instalări sau actualizări a aplicației. De pe
calculator, cu tunelul către baza de date deschis:

```
cd services/api
export DB_HOST=127.0.0.1 DB_PORT=15432 DB_NAME=rag DB_USER=postgres
export DB_PASSWORD="$(kubectl --context k3d-licenta -n rag get secret postgres -o jsonpath='{.data.password}' | base64 -d)"
# Parola pe care migrările o dau utilizatorului app_user la crearea lui.
export APP_USER_PASSWORD="$(kubectl --context k3d-licenta -n rag get secret postgres-app-user -o jsonpath='{.data.password}' | base64 -d)"
# Parola pe care migrările o dau utilizatorului app_worker la crearea lui.
export APP_WORKER_PASSWORD="$(kubectl --context k3d-licenta -n rag get secret postgres-app-worker -o jsonpath='{.data.password}' | base64 -d)"

uv run alembic upgrade head                              # aplică migrările neaplicate
uv run alembic current                                   # la ce migrare e baza
uv run alembic downgrade -1                              # desface ultima migrare
uv run alembic revision --rev-id 0009 -m "descriere"     # creează o migrare nouă
```

### Pipeline

La fiecare push, GitHub Actions (`.github/workflows/ci.yml`) verifică codul
(ruff, teste, cele ale `api` pe o bază de date PostgreSQL pornită pe loc), caută secrete în tot istoricul (gitleaks), scanează imaginile
(Trivy) și le publică în ghcr.io, pentru `linux/amd64` și `linux/arm64`, cu
SHA-ul commit-ului ca tag. O vulnerabilitate critică oprește publicarea;
excepțiile acceptate sunt în `.trivyignore`, fiecare cu motivul ei.

## Securitate

Ce impune deja repo-ul:

- fiecare container rulează fără root, cu sistemul de fișiere doar pentru
  citire, fără capabilități Linux și fără escaladare de privilegii;
- nicio parolă nu se află în repo: cele locale sunt generate la pornire și
  ținute în Secrete Kubernetes;
- baza de date, stocarea de fișiere și coada de mesaje nu sunt publicate în
  afara clusterului;
- imaginile și acțiunile din pipeline sunt fixate pe digest, respectiv pe
  SHA-ul commit-ului;
- commit-urile și istoricul sunt scanate după secrete, iar imaginile după
  vulnerabilități.

## Structura repo-ului

```
services/
  api/              serviciul HTTP (FastAPI): cod, teste, migrări, Dockerfile
  worker/           prelucrarea documentelor în fundal
  common/           cod folosit de ambele servicii, copiat în fiecare imagine;
                    acum: coada de mesaje (RabbitMQ) și stocarea de fișiere
deploy/
  helm/rag/         chart-ul Helm al aplicației (api, worker, migrări, RabbitMQ)
  platform/         setările pentru Traefik și pentru monitorizare
  local/            ce există doar pe clusterul local: descrierea lui,
                    PostgreSQL și Azurite
scripts/
  local-up.sh       pornește mediul local de la zero
  test-api.sh       rulează testele serviciului api pe o bază de date de aruncat
  eval-docs.sh      descarcă documentele de evaluare
  eval-model.py     compară modele de limbaj pe întrebările de evaluare
infra/terraform/    infrastructura din Azure
tests/
  eval/             întrebările de evaluare
  attacks/          prompturile de atac
docs/uml/           diagramele sistemului (PlantUML)
Tiltfile            dezvoltare locală cu Tilt
```

## Evaluarea modelelor de limbaj

Modelele candidate sunt comparate pe întrebări din ghiduri de cardiologie în
română, publicate de Ministerul Sănătății. Ghidurile nu au drept de
reproducere, deci nu se află în repo; se descarcă local, într-un dosar ignorat
de git:

```
scripts/eval-docs.sh
```

Compararea cere [Ollama](https://ollama.com) pornit, modelele descărcate și
programul `pdftotext`:

```
scripts/eval-model.py ruleaza MODEL [MODEL ...]     # pune întrebările fiecărui model
scripts/eval-model.py injectie MODEL [MODEL ...]    # trimite prompturile de atac
scripts/eval-model.py orbeste                       # amestecă răspunsurile, pentru notare fără numele modelului
scripts/eval-model.py raport                        # afișează tabelul comparativ
```

Întrebările sunt în `tests/eval/intrebari-model.toml`, iar prompturile de atac
în `tests/attacks/injectie-directa.toml`. Rezultatele rămân locale.

## Azure

Infrastructura din Azure e descrisă în `infra/terraform`: un cluster AKS cu un
node pool pentru aplicație și unul cu placă grafică pentru model, PostgreSQL
fără adresă publică, un cont de stocare, un seif de secrete și identitatea cu
care pipeline-ul instalează în cluster. Nimic nu a fost creat încă. Fișierele
se pot verifica fără cont Azure:

```
cd infra/terraform
terraform init
terraform validate
```

Starea Terraform (`terraform.tfstate`) conține parole și nu se comite.

## Licență

MIT; vezi `LICENSE`.
