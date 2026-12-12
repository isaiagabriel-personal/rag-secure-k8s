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
# Din câteva pagini ale ghidurilor face și variante scanate, PDF-uri doar cu
# imagini, pentru drumul de OCR. Are nevoie de pdftoppm (poppler) și de uv.
# Pentru clusterul de pe Mac pregătește, în tests/eval/docs/mac/, bucăți de
# câte 10 pagini cu paginile întrebărilor de evaluare.
#
# Poate fi rulat de mai multe ori: un fișier deja făcut nu e făcut din nou.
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

# Variantele scanate: câteva pagini din ghiduri, transformate în imagini și
# puse într-un PDF fără strat de text, ca documentul să treacă prin OCR.
# Paginile sunt cele pe care stau răspunsurile unor întrebări de evaluare.
# Pe fiecare linie: numele PDF-ului scanat, ghidul din care vine, prima și
# ultima pagină (numărate de la 1) și unghiul de rotire, în grade, al unei
# scanări puțin strâmbe.
SCANS="
scanat-insuficienta-cardiaca-p15-18.pdf esc-2021-insuficienta-cardiaca.pdf 15 18 0
scanat-sindroame-coronariene-p33-35.pdf esc-2023-sindroame-coronariene-acute.pdf 33 35 1
"

echo "$SCANS" | while read -r scan_name source first last angle; do
  [ -z "$scan_name" ] && continue
  if [ -f "$DEST/$scan_name" ]; then
    echo "Există deja: $scan_name"
    continue
  fi
  echo "Fac varianta scanată: $scan_name"
  # Dosar temporar pentru imaginile paginilor, șters la ieșirea din script.
  images="$(mktemp -d)"
  trap 'rm -rf "$images"' EXIT
  # pdftoppm desenează paginile first..last ca imagini PNG gri, la 200 de
  # puncte pe inch, cam ca un scaner de birou.
  pdftoppm -f "$first" -l "$last" -r 200 -gray -png "$DEST/$source" "$images/pagina"
  # Pillow, o bibliotecă Python de lucru cu imagini, rotește fiecare imagine
  # cu unghiul dat (marginile goale rămân albe) și le pune una după alta
  # într-un PDF. uv aduce Pillow doar pentru această rulare.
  uv run --quiet --no-project --with pillow python - "$images" "$angle" "$DEST/$scan_name.part" <<'PY'
import sys
from pathlib import Path

from PIL import Image

images_dir, angle, output = sys.argv[1], float(sys.argv[2]), sys.argv[3]
pages = [
    Image.open(path).rotate(angle, fillcolor=255)
    for path in sorted(Path(images_dir).glob("*.png"))
]
pages[0].save(output, "PDF", save_all=True, append_images=pages[1:], resolution=200)
PY
  mv "$DEST/$scan_name.part" "$DEST/$scan_name"
  rm -rf "$images"
done

# Setul pentru clusterul de pe Mac, care nu duce ghidurile întregi: bucăți de
# câte 10 pagini, doar cele pe care stau răspunsurile întrebărilor de
# evaluare, plus variantele scanate. Fiecare ghid are dosarul lui în
# tests/eval/docs/mac/, iar fiecare dosar devine o bază de cunoștințe.
# Pe fiecare linie: ghidul, dosarul lui și prima pagină a fiecărei bucăți.
PIECES="
esc-2021-insuficienta-cardiaca.pdf insuficienta-cardiaca 11 41
esc-2023-sindroame-coronariene-acute.pdf sindroame-coronariene 1 21 31 71
esc-2023-cardiomiopatii.pdf cardiomiopatii 11 41 51
"

echo "$PIECES" | while read -r source folder firsts; do
  [ -z "$source" ] && continue
  mkdir -p "$DEST/mac/$folder"
  # Bucățile se taie cu pypdf, adus de uv doar pentru această rulare; o bucată
  # deja tăiată nu e tăiată din nou.
  uv run --quiet --no-project --with pypdf python - "$DEST/$source" "$DEST/mac/$folder" $firsts <<'PY'
import sys
from pathlib import Path

from pypdf import PdfReader, PdfWriter

source, folder, firsts = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
reader = PdfReader(source)
for first in map(int, firsts):
    last = min(first + 9, len(reader.pages))
    output = folder / f"{source.stem}-p{first}-{last}.pdf"
    if output.exists():
        print(f"Există deja: {output.name}")
        continue
    writer = PdfWriter()
    # Paginile din pypdf sunt numărate de la 0.
    for page in reader.pages[first - 1 : last]:
        writer.add_page(page)
    writer.write(output)
    print(f"Tăiat: {output.name}")
PY
done
# Variantele scanate merg în dosarul ghidului din care vin.
cp -n "$DEST/scanat-insuficienta-cardiaca-p15-18.pdf" "$DEST/mac/insuficienta-cardiaca/"
cp -n "$DEST/scanat-sindroame-coronariene-p33-35.pdf" "$DEST/mac/sindroame-coronariene/"

echo
echo "Gata. Documentele sunt în: $DEST"
