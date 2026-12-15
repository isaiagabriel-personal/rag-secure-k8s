#!/usr/bin/env bash
# Rulează testele serviciului api pe o bază de date PostgreSQL de aruncat:
# pornește un container gol, aplică migrările, rulează testele și șterge
# containerul.
#
# Folosire: scripts/test-api.sh
# Ce urmează după nume ajunge la pytest, de exemplu:
#   scripts/test-api.sh tests/test_auth.py

# Oprește scriptul la prima comandă care eșuează (-e), la folosirea unei
# variabile nedefinite (-u) și la eșecul oricărei comenzi dintr-un lanț cu | .
set -euo pipefail

# Folderul repo-ului, indiferent de folderul din care e pornit scriptul.
REPO="$(cd "$(dirname "$0")/.." && pwd)"
# Aceeași imagine ca baza din cluster (deploy/local/postgres.yaml).
IMAGE=pgvector/pgvector:0.8.7-pg16@sha256:484e838076e04939d27d3e176e91c86eea96236126023be8d3059761122e579f
# Numele containerului de test.
CONTAINER=rag-test-postgres
# Portul de pe calculator pe care răspunde baza de test.
PORT=55432

# Parolele bazei de test, generate la fiecare rulare: a administratorului, a
# utilizatorului app_user și a utilizatorului app_worker.
ADMIN_PASSWORD="$(openssl rand -hex 16)"
APP_USER_PASSWORD="$(openssl rand -hex 16)"
APP_WORKER_PASSWORD="$(openssl rand -hex 16)"

# Șterge containerul, cu tot cu datele lui, la ieșirea din script, oricum
# s-ar termina: teste trecute, teste picate sau Ctrl+C.
trap 'docker rm -f -v "$CONTAINER" >/dev/null 2>&1' EXIT

# --- 1. Baza de date ---
# -d pornește containerul în fundal. POSTGRES_PASSWORD și POSTGRES_DB sunt
# citite de imagine la prima pornire: parola administratorului și numele
# bazei pe care o creează. -p face portul 5432 din container vizibil pe
# calculator la $PORT, doar pentru acest calculator, nu și pentru rețea.
docker run -d --name "$CONTAINER" \
  -e POSTGRES_PASSWORD="$ADMIN_PASSWORD" \
  -e POSTGRES_DB=rag \
  -p "127.0.0.1:${PORT}:5432" \
  "$IMAGE" >/dev/null
# Așteaptă, cel mult 60 de secunde, până când baza acceptă conexiuni.
# -h 127.0.0.1: la prima pornire imaginea rulează întâi un server provizoriu,
# care nu ascultă pe rețea; întrebarea pusă prin rețea primește răspuns doar
# de la serverul final.
for attempt in $(seq 1 60); do
  if docker exec "$CONTAINER" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; then
    break
  fi
  if [ "$attempt" -eq 60 ]; then
    echo "Baza de test nu a pornit în 60 de secunde." >&2
    exit 1
  fi
  sleep 1
done

# Adresa bazei de test, citită de common/database.py.
export DB_HOST=127.0.0.1 DB_PORT="$PORT" DB_NAME=rag
# Cheia cu care sunt semnate tokenurile în teste, generată la fiecare rulare.
export JWT_SIGNING_KEY="$(openssl rand -hex 32)"
cd "$REPO/services/api"

# --- 2. Migrările, ca administrator ---
# Variabilele scrise în fața comenzii sunt valabile doar pentru ea.
DB_USER=postgres DB_PASSWORD="$ADMIN_PASSWORD" APP_USER_PASSWORD="$APP_USER_PASSWORD" \
  APP_WORKER_PASSWORD="$APP_WORKER_PASSWORD" uv run alembic upgrade head

# --- 3. Testele, cu utilizatorul aplicației ---
# "$@": argumentele date scriptului, trimise mai departe la pytest.
# TEST_ADMIN_PASSWORD e citită doar de ajutoarele testelor (tests/helpers.py),
# care pregătesc și verifică rândurile ca administrator, fără Row-Level Security.
DB_USER=app_user DB_PASSWORD="$APP_USER_PASSWORD" \
  TEST_ADMIN_PASSWORD="$ADMIN_PASSWORD" uv run pytest "$@"
