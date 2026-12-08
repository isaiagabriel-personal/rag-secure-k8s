"""Testele citirii textului din PDF (app/pdf_text.py).

Nu au nevoie de bază de date: citesc un fișier din tests/files. Testul
paginii scanate cere programele pdftoppm și tesseract (cu limba ron) pe
mașina care rulează testele.
"""

from pathlib import Path

from app.pdf_text import read_pages

# Dosarul cu fișierele de probă, aflat lângă acest fișier.
FILES = Path(__file__).parent / "files"


def test_paginile_ies_in_ordinea_din_document():
    # two_pages.pdf: două pagini, cu textele „Pagina unu" și „Pagina doi".
    pages = read_pages(str(FILES / "two_pages.pdf"))

    assert pages == ["Pagina unu", "Pagina doi"]


def test_pagina_scanata_e_citita_prin_ocr():
    # scanned_page.pdf: o pagină fără text scris, doar cu imaginea unui rând.
    pages = read_pages(str(FILES / "scanned_page.pdf"))

    assert "Text citit din imagine" in pages[0]
