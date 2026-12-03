#!/usr/bin/env bash
# Descarcă documentele pe care se face evaluarea: ghiduri de cardiologie ale
# Societății Europene de Cardiologie (ESC), traduse în română și publicate de
# Ministerul Sănătății.
#
# Documentele nu stau în repo: ghidurile sunt publicate doar pentru uz
# personal și educațional, fără drept de reproducere. Repo-ul ține adresele
# lor și întrebările de evaluare; PDF-urile ajung în tests/eval/docs/, dosar
# ignorat de git.
#
# Poate fi rulat de mai multe ori: un fișier deja descărcat nu e luat din nou.
#
# Folosire: scripts/eval-docs.sh

# Oprește scriptul la prima comandă care eșuează (-e), la folosirea unei
# variabile nedefinite (-u) și la eșecul oricărei comenzi dintr-un lanț cu | .
set -euo pipefail

# Folderul repo-ului, indiferent de folderul din care e pornit scriptul.
REPO="$(cd "$(dirname "$0")/.." && pwd)"
# Dosarul în care ajung PDF-urile.
DEST="$REPO/tests/eval/docs"
# Adresa de la care se descarcă toate documentele.
BASE="https://ms.ro/media/documents"

# Lista documentelor, câte unul pe linie: numele sub care e salvat local,
# apoi numele fișierului de pe site. Numele local e scurt și fără diacritice,
# fiindcă apare în întrebările de evaluare ca trimitere la sursă.
DOCS="
esc-2021-insuficienta-cardiaca.pdf Ghidul_ESC_2021_pentru_diagnosticul_%C5%9Fi_tratamentul_insuficien%C5%A3ei_cardiace_acut_VNkc26r.pdf
esc-2023-sindroame-coronariene-acute.pdf Ghidul_ESC_2023_pentru_managementul_sindroamelor_coronariene_acute.pdf
esc-2023-cardiomiopatii.pdf Ghidul_ESC_2023_pentru_managementul_cardiomiopatiilor.pdf
"

mkdir -p "$DEST"

# read ia câte o linie din listă și o desparte la spațiu în cele două nume.
echo "$DOCS" | while read -r local_name remote_name; do
  # Sare peste liniile goale de la începutul și sfârșitul listei.
  [ -z "$local_name" ] && continue
  if [ -f "$DEST/$local_name" ]; then
    echo "Există deja: $local_name"
    continue
  fi
  echo "Descarc: $local_name"
  # --fail: un răspuns de eroare al site-ului oprește scriptul, în loc să fie
  # salvat ca PDF. --location urmează redirecționările. Fișierul e scris întâi
  # sub un nume temporar, ca o descărcare întreruptă să nu lase un PDF trunchiat
  # care ar trece drept descărcat.
  curl --fail --silent --show-error --location \
    --output "$DEST/$local_name.part" "$BASE/$remote_name"
  mv "$DEST/$local_name.part" "$DEST/$local_name"
done

echo
echo "Gata. Documentele sunt în: $DEST"
