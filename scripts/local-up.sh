#!/usr/bin/env bash
# Pornește mediul local de la zero: clusterul k3d și tot ce rulează în el.
#
# Poate fi rulat de mai multe ori: fiecare pas verifică ce există deja și
# face doar ce lipsește.
#
# Folosire: scripts/local-up.sh

# Oprește scriptul la prima comandă care eșuează (-e), la folosirea unei
# variabile nedefinite (-u) și la eșecul oricărei comenzi dintr-un lanț cu | .
set -euo pipefail

# Numele clusterului, același ca în deploy/local/k3d-config.yaml.
CLUSTER=licenta
# Numele sub care k3d înregistrează clusterul în kubeconfig. Toate comenzile
# kubectl și helm îl primesc explicit, ca scriptul să nu poată lucra din
# greșeală pe alt cluster configurat pe același calculator.
CONTEXT="k3d-${CLUSTER}"
# Folderul repo-ului, indiferent de folderul din care e pornit scriptul.
REPO="$(cd "$(dirname "$0")/.." && pwd)"

# Versiunile componentelor de platformă. Se schimbă împreună: fiecare versiune
# de Traefik cere o anumită versiune a standardului Gateway API (o afișează
# chart-ul la instalare).
GATEWAY_API_VERSION=v1.7.0
TRAEFIK_CHART_VERSION=43.0.0
# Chart-ul kube-prometheus-stack: Prometheus, Grafana și ajutoarele lor.
MONITORING_CHART_VERSION=94.2.0
# Chart-ul KEDA, care scalează workerul după lungimea cozii.
KEDA_CHART_VERSION=2.21.1

# Tag-ul imaginilor aplicației: SHA-ul unui commit pentru care pipeline-ul
# le-a publicat în ghcr.io. Toate serviciile primesc același tag. Implicit,
# ultimul commit de pe main cunoscut local (după git fetch sau git pull).
# Poate fi dat din afară:
#   IMAGE_TAG=<sha> scripts/local-up.sh
IMAGE_TAG="${IMAGE_TAG:-$(git -C "$REPO" rev-parse origin/main)}"

# --- 1. Uneltele necesare ---
for tool in docker k3d kubectl helm git openssl; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "Lipsește unealta: $tool. Vezi README, secțiunea Unelte necesare." >&2
    exit 1
  fi
done
if ! docker info >/dev/null 2>&1; then
  echo "Docker nu rulează. Pornește Docker Desktop și rulează din nou." >&2
  exit 1
fi

# --- 2. Clusterul ---
if k3d cluster list "$CLUSTER" >/dev/null 2>&1; then
  echo "Clusterul $CLUSTER există; îl pornesc dacă e oprit."
  k3d cluster start "$CLUSTER"
else
  k3d cluster create --config "$REPO/deploy/local/k3d-config.yaml"
fi
# Așteaptă până când toate nodurile sunt gata să primească poduri.
kubectl --context "$CONTEXT" wait --for=condition=Ready nodes --all --timeout=120s

# --- 3. Tipurile de obiecte ale standardului Gateway API ---
# Definițiile (CRD-uri) publicate de autorii standardului, canalul standard.
# Fără ele, API server-ul nu cunoaște obiectele Gateway și HTTPRoute.
kubectl --context "$CONTEXT" apply --server-side \
  -f "https://github.com/kubernetes-sigs/gateway-api/releases/download/${GATEWAY_API_VERSION}/standard-install.yaml"
# Așteaptă ca API server-ul să înceapă să servească noile tipuri.
kubectl --context "$CONTEXT" wait --for=condition=Established --timeout=60s \
  crd/gateways.gateway.networking.k8s.io crd/httproutes.gateway.networking.k8s.io

# --- 4. Traefik: proxy-ul invers de la intrarea în cluster ---
# --repo ia chart-ul direct de la adresa depozitului, fără ca depozitul să
# fie înregistrat dinainte pe calculator. --wait așteaptă până când podul
# trece proba de pregătire.
helm --kube-context "$CONTEXT" upgrade --install traefik traefik \
  --repo https://traefik.github.io/charts --version "$TRAEFIK_CHART_VERSION" \
  --namespace traefik --create-namespace \
  -f "$REPO/deploy/platform/traefik-values.yaml" \
  --wait --timeout 3m

# --- 5. Monitorizarea: Prometheus și Grafana ---
# Se instalează înaintea aplicației: chart-ul aduce tipul ServiceMonitor,
# pe care chart-ul aplicației îl folosește. Timpul de așteptare e mult mai
# lung decât la Traefik: se descarcă mai multe imagini, unele de peste 100 MB,
# iar pe o rețea lentă descărcarea singură trece de cinci minute. Helm merge
# mai departe imediat ce podurile sunt gata, deci limita nu încetinește nimic.
helm --kube-context "$CONTEXT" upgrade --install monitoring kube-prometheus-stack \
  --repo https://prometheus-community.github.io/helm-charts \
  --version "$MONITORING_CHART_VERSION" \
  --namespace monitoring --create-namespace \
  -f "$REPO/deploy/platform/monitoring-values.yaml" \
  --wait --timeout 10m

# --- 6. KEDA: scalarea workerului după lungimea cozii ---
# Se instalează înaintea aplicației: chart-ul aduce tipul ScaledObject, pe
# care chart-ul aplicației îl folosește (worker-scaledobject.yaml).
helm --kube-context "$CONTEXT" upgrade --install keda keda \
  --repo https://kedacore.github.io/charts --version "$KEDA_CHART_VERSION" \
  --namespace keda --create-namespace \
  --wait --timeout 5m

# --- 7. Parolele bazei de date ---
# Namespace-ul aplicației trebuie să existe înaintea Secretului. Comanda îl
# descrie fără să-l creeze (--dry-run=client -o yaml), iar apply îl creează
# doar dacă lipsește; create singur ar da eroare la a doua rulare.
kubectl --context "$CONTEXT" create namespace rag --dry-run=client -o yaml \
  | kubectl --context "$CONTEXT" apply -f -
# Secretul „postgres" ține parola administratorului bazei de date, sub cheia
# „password". E creat o singură dată, cu o parolă aleatoare de 48 de caractere
# hexazecimale; valoarea există doar în cluster. La rulările următoare e
# păstrat: o parolă nouă nu s-ar mai potrivi cu cea cu care baza a fost creată.
if ! kubectl --context "$CONTEXT" -n rag get secret postgres >/dev/null 2>&1; then
  kubectl --context "$CONTEXT" -n rag create secret generic postgres \
    --from-literal=password="$(openssl rand -hex 24)"
fi
# Secretul „postgres-app-user" ține, sub cheia „password", parola rolului
# app_user, cu care api se conectează la bază. Rolul e creat de migrări, care
# primesc aceeași parolă. E creat o singură dată; unul existent e păstrat,
# fiindcă o parolă nouă nu s-ar mai potrivi cu cea cu care a fost creat rolul.
if ! kubectl --context "$CONTEXT" -n rag get secret postgres-app-user >/dev/null 2>&1; then
  kubectl --context "$CONTEXT" -n rag create secret generic postgres-app-user \
    --from-literal=password="$(openssl rand -hex 24)"
fi
# Secretul „postgres-app-worker" ține, sub cheia „password", parola rolului
# app_worker, cu care worker se conectează la bază. Rolul e creat de migrări,
# care primesc aceeași parolă. E creat o singură dată; unul existent e păstrat,
# fiindcă o parolă nouă nu s-ar mai potrivi cu cea cu care a fost creat rolul.
if ! kubectl --context "$CONTEXT" -n rag get secret postgres-app-worker >/dev/null 2>&1; then
  kubectl --context "$CONTEXT" -n rag create secret generic postgres-app-worker \
    --from-literal=password="$(openssl rand -hex 24)"
fi

# --- 8. Baza de date ---
# PostgreSQL rulează în cluster doar local, deci e descris separat de chart-ul
# aplicației. apply creează obiectele sau le aduce la forma din fișier.
kubectl --context "$CONTEXT" apply -f "$REPO/deploy/local/postgres.yaml"
# Așteaptă până când podul bazei trece proba de pregătire, adică până când
# PostgreSQL acceptă conexiuni.
kubectl --context "$CONTEXT" -n rag rollout status statefulset/postgres --timeout=3m

# --- 9. Stocarea de fișiere ---
# Secretul „azurite" ține datele contului de stocare local, generate o singură
# dată; un Secret existent e păstrat. Are două chei:
#   accounts           „nume:cheie", forma în care Azurite își primește contul
#   connection-string  aceleași date plus adresa, forma în care le citesc
#                      serviciile aplicației
if ! kubectl --context "$CONTEXT" -n rag get secret azurite >/dev/null 2>&1; then
  # Numele contului de stocare local.
  STORAGE_ACCOUNT=raglocal
  # Cheia contului: 32 de octeți aleatori, scriși în base64, forma cerută de
  # protocolul Azure Storage.
  STORAGE_KEY="$(openssl rand -base64 32)"
  kubectl --context "$CONTEXT" -n rag create secret generic azurite \
    --from-literal=accounts="${STORAGE_ACCOUNT}:${STORAGE_KEY}" \
    --from-literal=connection-string="DefaultEndpointsProtocol=http;AccountName=${STORAGE_ACCOUNT};AccountKey=${STORAGE_KEY};BlobEndpoint=http://azurite:10000/${STORAGE_ACCOUNT};"
fi
# Azurite, emulatorul de Azure Blob Storage, rulează doar local.
kubectl --context "$CONTEXT" apply -f "$REPO/deploy/local/azurite.yaml"
kubectl --context "$CONTEXT" -n rag rollout status statefulset/azurite --timeout=3m

# --- 10. Parola cozii de mesaje ---
# RabbitMQ e pornit de chart-ul aplicației, dar parola lui trebuie să existe
# înaintea instalării chart-ului. Secretul „rabbitmq" o ține sub cheia
# „password"; e creat o singură dată, iar unul existent e păstrat.
if ! kubectl --context "$CONTEXT" -n rag get secret rabbitmq >/dev/null 2>&1; then
  kubectl --context "$CONTEXT" -n rag create secret generic rabbitmq \
    --from-literal=password="$(openssl rand -hex 24)"
fi

# --- 11. Cheia de semnare a tokenurilor ---
# Secretul „jwt" ține, sub cheia „signing-key", cheia cu care api semnează și
# verifică tokenurile de acces. E creat o singură dată; unul existent e
# păstrat, altfel tokenurile deja date ar deveni invalide.
if ! kubectl --context "$CONTEXT" -n rag get secret jwt >/dev/null 2>&1; then
  kubectl --context "$CONTEXT" -n rag create secret generic jwt \
    --from-literal=signing-key="$(openssl rand -hex 32)"
fi

# --- 12. Aplicația ---
# Chart-ul aplicației rulează întâi migrările bazei de date, apoi pornește
# RabbitMQ, api, worker și interfața web. Dacă migrările eșuează, instalarea se oprește.
# --wait așteaptă până când toate podurile trec probele de pregătire.
helm --kube-context "$CONTEXT" upgrade --install rag "$REPO/deploy/helm/rag" \
  --namespace rag --create-namespace \
  --set "api.image.tag=${IMAGE_TAG}" \
  --set "worker.image.tag=${IMAGE_TAG}" \
  --set "web.image.tag=${IMAGE_TAG}" \
  --wait --timeout 3m

echo
echo "Gata. Tag-ul imaginilor: ${IMAGE_TAG}"
echo "Verificare: curl -i http://127.0.0.1:8080/api/test  (răspunde api, cu 404 în format JSON)"
echo "Interfața: http://127.0.0.1:8080"
