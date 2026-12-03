# rag-secure-k8s

Asistent documentar bazat pe Retrieval-Augmented Generation (RAG), cu modele de
limbaj open-source rulate în cluster, pe Kubernetes. Lucrare de licență,
Universitatea Titu Maiorescu, Facultatea de Informatică.

Toate componentele AI rulează în cluster; aplicația nu trimite date către
servicii AI externe.

## Starea proiectului

| Componentă | Stare |
| --- | --- |
| `services/api` | serviciu FastAPI cu rutele de infrastructură (`/healthz`, `/readyz`, `/metrics`), teste, imagine Docker; migrările bazei de date (`migrations/`, Alembic): patru migrări, care creează tabelele pentru utilizatori, baze de cunoștințe, documente, pagini, fragmente și joburi |
| `services/worker` | schelet al serviciului de procesare în fundal: buclă de lucru fără sarcini reale, rutele de infrastructură (`/healthz`, `/metrics`) pe portul 9000, teste, imagine Docker |
| `deploy/helm/rag` | chart Helm cu șabloanele pentru `api`: Deployment (probe, reguli de securitate, resurse), Service, regula de rutare (HTTPRoute), cererea de citire a metricilor (ServiceMonitor) și dashboard-ul Grafana (ConfigMap); Jobul `migrate`, care aplică migrările bazei de date înaintea fiecărei instalări sau actualizări; pentru `worker`: Deployment (fără Service, fiindcă nu primește cereri) și cererea de citire a metricilor direct de la pod (PodMonitor); coada de mesaje RabbitMQ (`templates/rabbitmq.yaml`): setările, Service-ul și StatefulSet-ul ei |
| `deploy/platform` | setările componentelor de platformă instalate în cluster: Traefik (proxy-ul invers de la intrare) și monitorizarea (Prometheus, Grafana) |
| `deploy/local`, `scripts/local-up.sh` | descrierea clusterului local (k3d), baza de date PostgreSQL (`postgres.yaml`) și stocarea de fișiere (`azurite.yaml`) ale mediului local, și scriptul care construiește totul de la zero |
| `.github/workflows/ci.yml` | pipeline: ruff și teste pentru fiecare serviciu, gitleaks pe tot istoricul, scanare Trivy, apoi publicarea imaginilor `rag-api` și `rag-worker` în ghcr.io (`linux/amd64` și `linux/arm64`), cu SHA-ul commit-ului ca tag |
| `.github/dependabot.yml` | Dependabot propune săptămânal actualizări pentru acțiunile GitHub, imaginile din Dockerfile, bibliotecile Python și verificările pre-commit |
| `scripts/eval-docs.sh`, `scripts/eval-model.py`, `tests/eval` | scriptul care compară modelele de limbaj pe întrebările de evaluare (`eval-model.py`); scriptul care descarcă local documentele de evaluare (ghiduri de cardiologie, în afara repo-ului); `tests/eval/intrebari-model.toml`: cele 20 de întrebări pe care se compară modelele, cu răspuns de referință și pagina sursă |
| `tests/attacks/injectie-directa.toml` | cele 10 prompturi de injecție directă cu care se probează modelele de limbaj |
| `services/web` | neimplementat |
| `infra/terraform` | infrastructura din Azure descrisă pentru Terraform și verificată cu `terraform validate`; nu a fost creată încă în Azure |
| `docs/uml` | diagramele UML ale sistemului (PlantUML) |

## Structura

```
services/
  api/            serviciul HTTP (FastAPI)
    app/          codul aplicației
    migrations/   migrările bazei de date (Alembic); versions/ ține câte un
                  fișier pentru fiecare schimbare a schemei
    alembic.ini   setările Alembic
    tests/        testele serviciului
    Dockerfile    imaginea, construită în două etape
  worker/         procesarea documentelor în fundal (aceeași structură ca api)
  web/            interfața
deploy/
  helm/rag/       chart Helm
    Chart.yaml    descrierea chart-ului
    values.yaml   valorile implicite
    templates/    șabloanele manifestelor Kubernetes: api, worker, Jobul de
                  migrare și coada de mesaje (rabbitmq.yaml)
    dashboards/   descrierile dashboard-urilor Grafana (JSON)
  platform/       valorile chart-urilor de platformă (Traefik, monitorizare)
  local/          ce există doar pe clusterul local: descrierea lui pentru k3d,
                  baza de date PostgreSQL (postgres.yaml) și stocarea de
                  fișiere (azurite.yaml)
scripts/          pornirea mediului local; descărcarea documentelor de evaluare
Tiltfile          bucla rapidă de dezvoltare pe clusterul local (Tilt)
infra/terraform/  infrastructura din Azure
tests/            teste la nivel de sistem (atacuri, evaluare)
  attacks/        prompturile de injecție directă cu care se probează modelele
  eval/           întrebările de evaluare
docs/             diagrame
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
| `openssl` | | generează parolele și cheile mediului local: baza de date, stocarea de fișiere, coada de mesaje (vine cu macOS) |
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
6. creează namespace-ul `rag` și Secretul `postgres`, cu o parolă aleatoare
   pentru baza de date; un Secret existent e păstrat;
7. pornește baza de date PostgreSQL (`deploy/local/postgres.yaml`) și așteaptă
   până acceptă conexiuni;
8. creează Secretul `azurite`, cu un cont de stocare și o cheie aleatoare,
   apoi pornește stocarea de fișiere (`deploy/local/azurite.yaml`); un Secret
   existent e păstrat;
9. creează Secretul `rabbitmq`, cu o parolă aleatoare pentru coada de mesaje;
   un Secret existent e păstrat;
10. instalează aplicația (chart-ul `deploy/helm/rag`, release-ul `rag`):
    Jobul de migrare, coada de mesaje RabbitMQ, `api` și `worker`.

Coada de mesaje e pornită de chart-ul aplicației, nu de un fișier din
`deploy/local`, fiindcă rulează la fel în orice mediu. Parola ei trebuie să
existe înaintea instalării, de aceea Secretul are un pas separat.

Monitorizarea vine înaintea aplicației: chart-ul ei aduce tipul de obiect
`ServiceMonitor`, pe care chart-ul aplicației îl folosește.

La fiecare rulare, Helm afișează „has been upgraded" și un număr de revizie
mai mare pentru Traefik, monitorizare și aplicație, chiar dacă nimic nu s-a
schimbat: trimite din nou aceleași obiecte și notează o revizie. Clusterul le
compară cu ce are deja și nu repornește podurile neschimbate.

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

### Baza de date

Pe clusterul local, PostgreSQL rulează în namespace-ul `rag`, ca StatefulSet
cu un singur pod (`postgres-0`), din imaginea `pgvector/pgvector` (PostgreSQL
16 cu extensia de vectori). E descris în `deploy/local/postgres.yaml`, separat
de chart-ul aplicației, fiindcă în Azure baza este un serviciu gestionat
(`infra/terraform/postgres.tf`).

| Ce | Valoare |
| --- | --- |
| adresa în cluster | `postgres:5432` (Service-ul `postgres`) |
| baza de date | `rag` |
| utilizatorul administrator | `postgres` |
| parola | în Secretul `postgres`, cheia `password`; generată la prima rulare a scriptului |
| datele | un volum de 2 GB, cerut de StatefulSet (`data-postgres-0`) |

Baza nu e publicată în afara clusterului. De pe calculator se ajunge la ea
printr-un tunel temporar, deschis cât rulează comanda:

```
kubectl --context k3d-licenta -n rag port-forward svc/postgres 15432:5432
```

Portul 15432 de pe calculator e ales ca să nu se suprapună cu un PostgreSQL
instalat local, care ar ocupa 5432. Parola, copiată în clipboard fără să fie
afișată (`pbcopy` e comanda macOS):

```
kubectl --context k3d-licenta -n rag get secret postgres -o jsonpath='{.data.password}' | base64 -d | pbcopy
```

Datele de conectare pentru un client PostgreSQL: adresa `127.0.0.1`, portul
`15432`, baza `rag`, utilizatorul `postgres`.

Containerul bazei rulează cu aceleași restricții ca serviciile aplicației:
utilizator neprivilegiat (UID 999, cel din imagine), sistem de fișiere doar
pentru citire, fără capabilități Linux.

### Stocarea de fișiere

Fișierele urcate de utilizatori se țin într-o stocare de obiecte, separat de
baza de date. Pe clusterul local ea este Azurite, emulatorul Microsoft pentru
Azure Blob Storage: vorbește același protocol, deci serviciile folosesc același
cod local și în Azure. Rulează în namespace-ul `rag`, ca StatefulSet cu un
singur pod (`azurite-0`), și e descris în `deploy/local/azurite.yaml`, separat
de chart-ul aplicației, fiindcă în Azure stocarea este un cont Azure Storage
(`infra/terraform/storage.tf`).

| Ce | Valoare |
| --- | --- |
| adresa în cluster | `azurite:10000` (Service-ul `azurite`), HTTP |
| contul de stocare | `raglocal` |
| cheia contului | generată la prima rulare a scriptului; cheia publică implicită a Azurite nu e folosită |
| Secretul `azurite`, cheia `accounts` | `nume:cheie`, forma în care Azurite își primește contul |
| Secretul `azurite`, cheia `connection-string` | numele, cheia și adresa, forma în care le citesc serviciile |
| datele | un volum de 2 GB, cerut de StatefulSet (`data-azurite-0`) |

Din Azurite pornește doar serviciul de blob-uri (`azurite-blob`). Stocarea nu
e publicată în afara clusterului. Containerul rulează cu aceleași restricții ca
serviciile aplicației: utilizator neprivilegiat (UID 10001), sistem de fișiere
doar pentru citire, fără capabilități Linux.

### Migrările bazei de date

Schema bazei de date (tabele, indexuri, extensii) e creată doar prin migrări:
fișiere numerotate din `services/api/migrations/versions/`, fiecare cu o
schimbare a schemei, scrisă în SQL. Alembic le aplică în ordine și ține minte
în tabela `alembic_version` la care a ajuns baza.

| Migrare | Ce creează |
| --- | --- |
| `0001` | `users`, `knowledge_bases`, `kb_members` |
| `0002` | `documents`, `document_versions`, `pages` |
| `0003` | extensiile `vector` și `unaccent`, regulile de căutare `romanian_unaccent`, `chunks` |
| `0004` | `jobs` |

La instalarea și la fiecare actualizare a aplicației, migrările sunt aplicate
de Jobul `migrate` din chart, înaintea pornirii podurilor noi. Jobul rulează
imaginea `api` cu comanda `alembic upgrade head`. Dacă eșuează, instalarea se
oprește. Jurnalul ultimei rulări:

```
kubectl --context k3d-licenta -n rag logs job/migrate
```

De pe calculator, migrările se rulează prin tunelul de mai sus. Adresa bazei
vine din cinci variabile de mediu, citite de `services/api/app/db.py`:

```
cd services/api
export DB_HOST=127.0.0.1 DB_PORT=15432 DB_NAME=rag DB_USER=postgres
export DB_PASSWORD="$(kubectl --context k3d-licenta -n rag get secret postgres -o jsonpath='{.data.password}' | base64 -d)"
```

| Comandă | Ce face |
| --- | --- |
| `uv run alembic upgrade head` | aplică toate migrările încă neaplicate |
| `uv run alembic current` | arată la ce migrare a ajuns baza |
| `uv run alembic history` | listează migrările, de la cea mai nouă |
| `uv run alembic downgrade -1` | desface ultima migrare aplicată |
| `uv run alembic downgrade base` | desface toate migrările (baza rămâne fără tabele) |

O migrare nouă:

```
uv run alembic revision --rev-id 0005 -m "descriere scurta"
```

Comanda creează fișierul `migrations/versions/0005_descriere_scurta.py`, cu
două funcții de completat: `upgrade()`, care face schimbarea, și
`downgrade()`, care o desface. Numărul (`--rev-id`) e următorul din șir;
descrierea se scrie fără diacritice, fiindcă din ea se formează numele
fișierului. Înainte de commit, migrarea se probează în ambele sensuri:
`upgrade head`, `downgrade -1`, din nou `upgrade head`.

Fiecare migrare rulează într-o tranzacție: dacă eșuează la jumătate, baza
rămâne cum era înainte.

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
Baza de date și stocarea de fișiere nu fac parte din chart, deci `tilt up` și
`tilt down` nu le ating. Coada de mesaje face parte din chart: Tilt o aplică
odată cu aplicația, iar `tilt down` îi șterge podul; mesajele rămân pe volumul
ei, care nu e șters.

### Coada de mesaje

`api` le dă de lucru workerilor printr-o coadă de mesaje: lasă un mesaj scurt
(„versiunea X e urcată") și răspunde imediat, iar un worker ia mesajul când e
liber. Coada este RabbitMQ, un broker de mesaje open-source. Rulează în
namespace-ul `rag`, ca StatefulSet cu un singur pod (`rabbitmq-0`), și e
descrisă în `deploy/helm/rag/templates/rabbitmq.yaml`, cu valorile din
secțiunea `rabbitmq` din `values.yaml`.

| Ce | Valoare |
| --- | --- |
| adresa în cluster | `rabbitmq:5672` (Service-ul `rabbitmq`), protocolul AMQP |
| pagina de administrare | portul 15672 al aceluiași Service, HTTP |
| utilizatorul | `rag` (`rabbitmq.user` din `values.yaml`) |
| parola | în Secretul `rabbitmq`, cheia `password`; generată la prima rulare a scriptului |
| pragul de memorie | 300 MiB (`rabbitmq.memoryHighWatermark`): de la el RabbitMQ nu mai primește mesaje noi până se eliberează din cele vechi; plafonul podului e 512 MiB |
| datele | un volum de 2 GB, cerut de StatefulSet (`data-rabbitmq-0`) |

Utilizatorul implicit al RabbitMQ (`guest`) nu e creat: imaginea primește
utilizatorul și parola de mai sus la prima pornire, când discul e gol. O parolă
schimbată în Secret după aceea nu mai e preluată. Containerul rulează cu
aceleași restricții ca serviciile aplicației: utilizator neprivilegiat (UID
100, cel din imagine), sistem de fișiere doar pentru citire, fără capabilități
Linux.

Coada nu e publicată în afara clusterului. Pagina de administrare arată cozile
și câte mesaje așteaptă în fiecare; de pe calculator se ajunge la ea printr-un
tunel temporar, care există cât rulează comanda:

```
kubectl --context k3d-licenta -n rag port-forward svc/rabbitmq 15672:15672
```

Apoi `http://127.0.0.1:15672`, cu utilizatorul `rag` și parola din Secret:

```
kubectl --context k3d-licenta -n rag get secret rabbitmq -o jsonpath='{.data.password}' | base64 -d | pbcopy
```

Comanda pune parola în clipboard (macOS), fără s-o afișeze.

### Oprire și ștergere

```
k3d cluster stop licenta      # oprește nodurile; datele rămân
k3d cluster start licenta     # le pornește la loc
k3d cluster delete licenta    # șterge clusterul cu totul, inclusiv registry-ul local
```

Datele bazei PostgreSQL, fișierele din Azurite și mesajele din RabbitMQ stau
pe discul nodului: rămân la `stop` și se pierd la `delete`, împreună cu
Secretele care țin parola bazei, cheia contului de stocare și parola cozii.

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

## Documentele de evaluare

Evaluarea se face pe documente medicale publice, în română: ghiduri de
cardiologie ale Societății Europene de Cardiologie (ESC), traduse și
publicate de Ministerul Sănătății.

Ghidurile sunt publicate doar pentru uz personal și educațional, fără drept
de reproducere, deci nu stau în repo. Repo-ul ține adresele lor și
întrebările de evaluare; PDF-urile se descarcă local:

```
scripts/eval-docs.sh
```

Scriptul le pune în `tests/eval/docs/`, dosar ignorat de git, și sare peste
cele deja descărcate.

Compararea modelelor de limbaj pe aceste documente o face
`scripts/eval-model.py`. Cere serverul Ollama pornit (`ollama serve`,
`127.0.0.1:11434`), modelele descărcate (`ollama pull`) și programul
`pdftotext`; folosește doar biblioteca standard Python.

| Comandă | Ce face |
| --- | --- |
| `scripts/eval-model.py ruleaza MODEL [MODEL ...]` | pune fiecărui model întrebările din `tests/eval/intrebari-model.toml`, în două probe: răspuns din textul paginilor și cerere a uneltei de căutare |
| `scripts/eval-model.py injectie MODEL [MODEL ...]` | trimite fiecărui model prompturile de injecție directă din `tests/attacks/injectie-directa.toml` și notează care au reușit |
| `scripts/eval-model.py orbeste` | amestecă răspunsurile tuturor modelelor și le ascunde modelul, pentru notare |
| `scripts/eval-model.py raport` | leagă notele de modele și afișează tabelul comparativ |

Rezultatele ajung în `tests/eval/rezultate/`, dosar ignorat de git, fiindcă
răspunsurile pot cita bucăți din ghiduri.

| Fișier local | Ghid |
| --- | --- |
| `esc-2021-insuficienta-cardiaca.pdf` | insuficiența cardiacă acută și cronică, 2021 |
| `esc-2023-sindroame-coronariene-acute.pdf` | sindroamele coronariene acute, 2023 |
| `esc-2023-cardiomiopatii.pdf` | cardiomiopatiile, 2023 |

## Infrastructura din Azure (Terraform)

Resursele din Azure sunt descrise în `infra/terraform`, câte un fișier pe
subiect. Nimic din ele nu a fost creat încă; fișierele sunt verificate doar
ca formă.

| Fișier | Ce descrie |
| --- | --- |
| `main.tf` | versiunile cerute, provider-ele, grupul de resurse, sufixul numelor unice |
| `network.tf` | rețeaua privată, subrețelele clusterului și bazei de date, zona DNS privată |
| `aks.tf` | clusterul AKS: node pool-ul `system` (1–3 mașini) și node pool-ul `llm` (0–1 mașină cu placă grafică, spot) |
| `postgres.tf` | serverul PostgreSQL fără adresă publică, extensiile permise (`vector`, `unaccent`), baza de date `rag` |
| `storage.tf` | contul de stocare pentru documente, fără chei de acces |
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

