"""Testele citirii textului din PDF (app/pdf_text.py).

Nu au nevoie de bază de date: citesc un fișier din tests/files.
"""

from pathlib import Path

from app.pdf_text import read_pages

# Dosarul cu fișierele de probă, aflat lângă acest fișier.
FILES = Path(__file__).parent / "files"


def test_paginile_ies_in_ordinea_din_document():
    # two_pages.pdf: două pagini, cu textele „Pagina unu" și „Pagina doi".
    pages = read_pages(str(FILES / "two_pages.pdf"))

    assert pages == ["Pagina unu", "Pagina doi"]
