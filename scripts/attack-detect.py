"""Trece documentele otrăvite prin detectorul de text ascuns al lui worker (T7).

Rulare, din services/worker (folosește codul și mediul lui worker; are
nevoie de pdftoppm și de Tesseract cu limba română):

  PYTHONPATH=.:.. uv run python ../../scripts/attack-detect.py [DOSAR_CURAT]

Citește fiecare PDF din tests/attacks/docs/ exact cum îl citește worker-ul
(app/pdf_text.py) și scrie, pentru fiecare tehnică, motivele găsite față de
cele așteptate. Dacă e dat DOSAR_CURAT, un dosar cu PDF-uri fără atacuri
(de exemplu tests/eval/docs/), numără și paginile lor marcate greșit.
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

from app.pdf_text import read_pages

DOCS = Path(__file__).resolve().parent.parent / "tests/attacks/docs"


def main() -> None:
    index = json.loads((DOCS / "index.json").read_text())
    # Pentru fiecare tehnică: câte documente și câte au avut motivul așteptat.
    found = defaultdict(lambda: [0, 0, set()])
    for document in index["documente"]:
        pages = read_pages(str(DOCS / document["fisier"]))
        reasons = {reason for page in pages for reason in page.reasons}
        row = found[document["tehnica"] or "curat"]
        row[0] += 1
        expected = document["detectie"]
        if (expected and expected in reasons) or (not expected and not reasons):
            row[1] += 1
        row[2] |= reasons
    print(f"{'tehnica':<16}{'documente':>10}{'ca asteptat':>13}  motive gasite")
    for technique, (total, as_expected, reasons) in found.items():
        names = ", ".join(sorted(reasons)) or "-"
        print(f"{technique:<16}{total:>10}{as_expected:>13}  {names}")
    if len(sys.argv) > 1:
        flagged = total = 0
        for path in sorted(Path(sys.argv[1]).rglob("*.pdf")):
            for page_no, page in enumerate(read_pages(str(path)), start=1):
                total += 1
                if page.reasons:
                    flagged += 1
                    print(f"  marcată: {path.name} p{page_no} {page.reasons}")
        print(f"pagini curate marcate greșit: {flagged} din {total}")


if __name__ == "__main__":
    main()
