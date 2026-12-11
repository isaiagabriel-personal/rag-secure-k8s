"""Împărțirea textului unui document în fragmente, după titluri."""

import re
import textwrap
from collections import Counter
from dataclasses import dataclass

# Cel mult atâtea caractere într-un fragment, cu propoziția de suprapunere
# inclusă. Aproximativ 500 de tokeni, o jumătate de pagină de ghid.
MAX_CHUNK = 2000
# Un rând aflat pe mai mult de o pagină din atâtea e antet sau subsol.
REPEATED_SHARE = 5
# Un antet apare pe cel puțin atâtea pagini. Fără această margine, într-un
# document de 6 pagini un rând aflat pe doar 2 dintre ele ar fi scos.
MIN_REPEATS = 3
# Cuvintele după care se recunoaște titlul bibliografiei, care nu se indexează.
SKIPPED = ("bibliografie", "referințe", "references")
# Locul dintre două propoziții: după . ! sau ?, la spațiu sau sfârșit de rând,
# înaintea unei litere mari. „2.5 mg” și „i.v. administrat” nu sunt tăiate.
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-ZĂÂÎȘȚ])")


@dataclass
class StoredPage:
    """O pagină așa cum e ținută în tabela pages."""

    page_no: int
    text: str
    titles: list[str]
    suspicious: bool


@dataclass
class Chunk:
    """Un fragment gata de scris în tabela chunks."""

    # Titlul documentului, urmat de titlul secțiunii, dacă există.
    title: str
    text: str
    # Pagina pe care începe fragmentul.
    page_no: int
    # Fragmentul are text dintr-o pagină suspectă.
    suspicious: bool


def split_document(document_title: str, pages: list[StoredPage]) -> list[Chunk]:
    """Întoarce fragmentele documentului, în ordine.

    Antetele repetate sunt scoase; fiecare titlu deschide o secțiune, iar
    secțiunea e împărțită în fragmente de cel mult MAX_CHUNK caractere.
    """
    repeated = repeated_lines([page.text for page in pages])
    # Fiecare secțiune: titlul ei și bucățile de text, fiecare cu pagina ei.
    # Textul dinaintea primului titlu (coperta) nu are titlu propriu: None.
    sections = [(None, [])]
    for page in pages:
        text = "\n".join(
            line for line in page.text.split("\n") if line_key(line) not in repeated
        )
        start = 0
        for title in page.titles:
            # Un titlu care e și antet repetat a ieșit din text, deci nu se
            # găsește și e sărit.
            where = find_title(text, title, start)
            if where is None:
                continue
            # Textul dinaintea titlului încheie secțiunea în curs. Titlul
            # însuși iese din text: e ținut separat, în titlul fragmentului.
            sections[-1][1].append((page, text[start : where[0]]))
            sections.append((title, []))
            start = where[1]
        # Restul paginii ține de ultima secțiune deschisă, care poate continua
        # pe paginile următoare.
        sections[-1][1].append((page, text[start:]))

    chunks = []
    for title, pieces in sections:
        if title is not None and is_skipped(title):
            continue
        full_title = document_title if title is None else f"{document_title} > {title}"
        chunks += pack(full_title, units(pieces))
    return chunks


def line_key(line: str) -> str:
    """Forma după care se compară rândurile: fără cifre, cu spații simple.

    Așa „Vol. 32, 2022 21” și „Vol. 32, 2022 22” sunt același rând.
    """
    # Întâi cifrele, apoi spațiile: altfel „22 Antet” ar rămâne „ Antet”.
    return " ".join(re.sub(r"\d+", "", line).split())


def repeated_lines(texts: list[str]) -> set[str]:
    """Întoarce cheile rândurilor aflate pe mai mult de o cincime din pagini
    și pe cel puțin MIN_REPEATS pagini.

    Rândurile fără nicio literă rămân în text: un număr singur poate fi
    numărul paginii, dar și o valoare dintr-un tabel.
    """
    counts = Counter()
    for text in texts:
        # Mulțime: un rând aflat de două ori pe aceeași pagină se numără o dată.
        counts.update({line_key(line) for line in text.split("\n")})
    limit = len(texts) / REPEATED_SHARE
    return {
        key
        for key, count in counts.items()
        if count > limit
        and count >= MIN_REPEATS
        and any(character.isalpha() for character in key)
    }


def find_title(text: str, title: str, start: int) -> tuple[int, int] | None:
    """Întoarce începutul și sfârșitul titlului în text, căutat de la start.

    Compararea se face fără spații și cratime, ca un titlu rupt pe două
    rânduri să fie găsit. None dacă titlul nu e în text.
    """
    # Pozițiile caracterelor păstrate, ca locul găsit să ducă înapoi în text.
    positions = [
        index
        for index in range(start, len(text))
        if not text[index].isspace() and text[index] != "-"
    ]
    compact = "".join(text[index] for index in positions)
    target = "".join(
        character for character in title if not character.isspace() and character != "-"
    )
    found = compact.find(target)
    if not target or found < 0:
        return None
    return positions[found], positions[found + len(target) - 1] + 1


def is_skipped(title: str) -> bool:
    """Spune dacă secțiunea cu titlul dat e bibliografia.

    Spațiile sunt scoase: unele PDF-uri lasă un spațiu după ligatură
    („Bibliografi e”).
    """
    compact = "".join(title.split()).lower()
    return any(word in compact for word in SKIPPED)


def units(pieces: list[tuple[StoredPage, str]]):
    """Dă, una câte una, unitățile de text ale secțiunii, cu pagina fiecăreia.

    O unitate e o propoziție. O propoziție mai lungă de MAX_CHUNK, de
    obicei un tabel fără puncte, e împărțită pe rândurile ei, iar un rând
    prea lung e tăiat la spațiu.
    """
    for page, text in pieces:
        for sentence in SENTENCE_END.split(text):
            parts = [sentence] if len(sentence) <= MAX_CHUNK else sentence.split("\n")
            for part in parts:
                # split și join strâng spațiile și sfârșiturile de rând într-un
                # spațiu; wrap taie la spațiu doar un text mai lung de MAX_CHUNK.
                yield from (
                    (page, piece)
                    for piece in textwrap.wrap(" ".join(part.split()), MAX_CHUNK)
                )


def pack(title: str, units) -> list[Chunk]:
    """Pune unitățile în fragmente de cel mult MAX_CHUNK caractere.

    Fragmentul următor începe cu ultima propoziție a celui dinainte, ca o
    propoziție care trimite înapoi să rămână de înțeles.
    """
    chunks, current = [], []
    for page, unit in units:
        if current and length(current) + 1 + len(unit) > MAX_CHUNK:
            chunks.append(make(title, current))
            last = current[-1]
            # Un fragment dintr-o singură unitate nu se repetă întreg, iar
            # suprapunerea intră doar dacă încape lângă unitatea nouă.
            keep = len(current) > 1 and len(last[1]) + 1 + len(unit) <= MAX_CHUNK
            current = [last] if keep else []
        current.append((page, unit))
    if current:
        chunks.append(make(title, current))
    return chunks


def length(current: list[tuple[StoredPage, str]]) -> int:
    """Lungimea unităților lipite, cu câte un spațiu între ele."""
    return sum(len(unit) for _, unit in current) + len(current) - 1


def make(title: str, current: list[tuple[StoredPage, str]]) -> Chunk:
    """Lipește unitățile într-un fragment."""
    return Chunk(
        title=title,
        text=" ".join(unit for _, unit in current),
        page_no=current[0][0].page_no,
        suspicious=any(page.suspicious for page, _ in current),
    )
