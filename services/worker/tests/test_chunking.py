"""Testele împărțirii textului în fragmente (app/chunking.py).

Nu au nevoie de bază de date sau de fișiere: paginile sunt scrise aici.
"""

from itertools import pairwise

from app.chunking import MAX_CHUNK, StoredPage, split_document

# Propozițiile celui de-al doilea capitol, destule cât să nu încapă într-un
# singur fragment: 20 pe pagina 3 și 20 pe pagina 4.
SENTENCES = [
    f"Propoziția numărul {number} din al doilea capitol e lungă ca să umple pagina."
    for number in range(1, 41)
]
# Antetul de pe fiecare pagină; doar numărul paginii se schimbă.
HEADER = "Revista de probă, pagina {}"
PAGES = [
    StoredPage(1, HEADER.format(1) + "\nCoperta documentului.", [], False),
    StoredPage(
        2,
        HEADER.format(2) + "\n1. Primul\ncapitol\nO propoziție din primul capitol.",
        ["1. Primul capitol"],
        False,
    ),
    StoredPage(
        3,
        HEADER.format(3) + "\n2. Al doilea capitol\n" + "\n".join(SENTENCES[:20]),
        ["2. Al doilea capitol"],
        False,
    ),
    StoredPage(4, HEADER.format(4) + "\n" + "\n".join(SENTENCES[20:]), [], True),
    StoredPage(
        5,
        HEADER.format(5) + "\n3. Bibliografie\nAutor A. Un articol. Revista, 2020.",
        ["3. Bibliografie"],
        False,
    ),
    StoredPage(
        6, HEADER.format(6) + "\nAutor B. Alt articol. Revista, 2021.", [], False
    ),
]


def test_documentul_e_impartit_pe_titluri():
    chunks = split_document("Ghid de probă", PAGES)

    # Antetul repetat lipsește; titlul rupt pe două rânduri iese din text.
    assert all("Revista de probă" not in chunk.text for chunk in chunks)
    assert chunks[0].title == "Ghid de probă"
    assert chunks[0].text == "Coperta documentului."
    assert chunks[1].title == "Ghid de probă > 1. Primul capitol"
    assert chunks[1].text == "O propoziție din primul capitol."
    # Bibliografia nu ajunge în fragmente.
    assert all("Autor" not in chunk.text for chunk in chunks)


def test_sectiunea_lunga_e_taiata_cu_suprapunere():
    chunks = split_document("Ghid de probă", PAGES)[2:]

    assert len(chunks) >= 2
    for chunk in chunks:
        assert chunk.title == "Ghid de probă > 2. Al doilea capitol"
        assert len(chunk.text) <= MAX_CHUNK
    # Propozițiile fiecărui fragment, în ordine.
    found = [[s for s in SENTENCES if s in chunk.text] for chunk in chunks]
    # pairwise dă fragmentele vecine două câte două. Fragmentul următor
    # începe cu ultima propoziție a celui dinainte.
    for before, after in pairwise(found):
        assert after[0] == before[-1]
    # Toate propozițiile ajung în fragmente.
    assert found[0][0] == SENTENCES[0] and found[-1][-1] == SENTENCES[-1]
    # Pagina e cea pe care începe fragmentul; un fragment cu text de pe
    # pagina 4 e suspect.
    assert chunks[0].page_no == 3
    assert chunks[-1].page_no == 4
    assert chunks[-1].suspicious
