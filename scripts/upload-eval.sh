#!/usr/bin/env bash
# Urcă setul de evaluare în clusterul de pe Mac, prin api: fiecare dosar din
# tests/eval/docs/mac/ (făcut de scripts/eval-docs.sh) devine o bază de
# cunoștințe nouă, numită „Eval <dosar>", cu PDF-urile lui.
#
# Parola e cerută în terminal și nu apare pe ecran, în istoricul comenzilor
# sau în lista proceselor.
#
# Folosire: scripts/upload-eval.sh <email>
#   API_URL schimbă adresa lui api (implicit http://127.0.0.1:8080/api).

set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
API="${API_URL:-http://127.0.0.1:8080/api}"
EMAIL="$1"

read -r -s -p "Parola pentru $EMAIL: " PASSWORD
echo

# jq scrie corpul JSON al cererii, ca ghilimelele din parolă să nu-l strice;
# curl îl citește de pe intrarea standard (-d @-). --fail oprește scriptul la
# un răspuns de eroare.
TOKEN=$(jq -n --arg email "$EMAIL" --arg password "$PASSWORD" '{email: $email, password: $password}' |
  curl --fail --silent --show-error -X POST "$API/auth/login" \
    -H 'Content-Type: application/json' -d @- | jq -r .access_token)

for folder in "$REPO"/tests/eval/docs/mac/*/; do
  name="Eval $(basename "$folder")"
  kb_id=$(jq -n --arg name "$name" '{name: $name}' |
    curl --fail --silent --show-error -X POST "$API/knowledge-bases" \
      -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d @- | jq -r .id)
  echo "Baza: $name ($kb_id)"
  for pdf in "$folder"*.pdf; do
    # Răspunsul are id-ul versiunii și starea ei, „uploaded".
    version=$(curl --fail --silent --show-error -X POST "$API/knowledge-bases/$kb_id/documents" \
      -H "Authorization: Bearer $TOKEN" -F "file=@$pdf" | jq -r .version_id)
    echo "  $(basename "$pdf")  versiunea $version"
  done
done
