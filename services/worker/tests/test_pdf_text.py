"""Testele citirii textului din PDF (app/pdf_text.py).

Nu au nevoie de bază de date: citesc câte un fișier din tests/files. Testul
paginii scanate cere programele pdftoppm și tesseract (cu limba ron) pe
mașina care rulează testele.
"""

from pathlib import Path

from app.pdf_text import read_pages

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
