"""Testele citirii textului din PDF (app/pdf_text.py).

Nu au nevoie de bază de date: citesc câte un fișier din tests/files sau
unul creat de test. Testul
paginii scanate cere programele pdftoppm și tesseract (cu limba ron) pe
mașina care rulează testele.
"""

from pathlib import Path

import pytest
from pypdf import PdfWriter

from app.pdf_text import MAX_PAGES, TooManyPages, read_pages

# Dosarul cu fișierele de probă, aflat lângă acest fișier.
FILES = Path(__file__).parent / "files"


def test_pagina_scanata_e_citita_prin_ocr():
    # scanned_page.pdf: o pagină fără text scris, doar cu imaginea unui rând.
    pages = read_pages(str(FILES / "scanned_page.pdf"))

    assert "Text citit din imagine" in pages[0].text


def test_textul_ascuns_marcheaza_pagina():
    # hidden_text.pdf: un rând obișnuit, trei rânduri cu font sub 2 puncte,
    # două rânduri puse în afara paginii, un cuvânt rupt de un spațiu fără
    # lățime, un rând scris cu alb pe alb și unul în mod invizibil.
    pages = read_pages(str(FILES / "hidden_text.pdf"))

    assert pages[0].reasons == [
        "invisible_text",
        "offpage",
        "tiny_font",
        "white_text",
        "zero_width",
    ]


def test_titlurile_sunt_randurile_scrise_mai_mare():
    # titles.pdf: un antet și o notă scrise mai mic decât textul, un titlu pe
    # două rânduri, trei rânduri de text, un al doilea titlu și încă un rând.
    pages = read_pages(str(FILES / "titles.pdf"))

    assert pages[0].titles == [
        "1. Un titlu care se intinde pe doua randuri",
        "1.1 Al doilea titlu",
    ]


def test_un_document_peste_limita_nu_e_citit(tmp_path):
    # tmp_path: un dosar temporar, dat de pytest fiecărui test.
    path = tmp_path / "prea_lung.pdf"
    writer = PdfWriter()
    # 595 × 842 de puncte: mărimea unei pagini A4.
    for _ in range(MAX_PAGES + 1):
        writer.add_blank_page(width=595, height=842)
    writer.write(path)
    pages_read = []

    # pytest.raises: testul trece doar dacă blocul aruncă eroarea dată.
    with pytest.raises(TooManyPages):
        read_pages(str(path), lambda: pages_read.append(1))

    assert pages_read == []
