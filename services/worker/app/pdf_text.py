"""Citirea textului din paginile unui PDF: scris în pagină sau scanat."""

import subprocess
from dataclasses import dataclass

from pypdf import PdfReader

from app.hidden_text import (
    UnseenTextFinder,
    has_invisible_characters,
    has_light_spot,
    piece_reasons,
)
from app.titles import TitleFinder, normal_size
from common.normalize import normalize

# Limba pe care o caută Tesseract: „ron" e modelul pentru română.
OCR_LANGUAGE = "ron"
# Rezoluția la care e desenată pagina, în puncte pe inch; text, fiindcă e
# dată ca argument unui program.
OCR_DPI = "300"
# Câte secunde are voie să dureze fiecare dintre cele două programe.
OCR_TIMEOUT = 60
# Cel mai mare număr de pagini primit într-un document.
MAX_PAGES = 300


class TooManyPages(Exception):
    """Documentul are mai multe pagini decât MAX_PAGES."""


# dataclass scrie singur crearea obiectului: Page("un text", ["tiny_font"]).
@dataclass
class Page:
    """O pagină citită: textul, semnele de text ascuns și titlurile ei."""

    text: str
    # Gol la o pagină obișnuită. Valorile posibile sunt în app/hidden_text.py.
    reasons: list[str]
    # Titlurile din pagină, în ordine. Gol la o pagină scanată sau fără titluri.
    titles: list[str]


def read_pages(path: str, page_done=lambda: None) -> list[Page]:
    """Întoarce paginile PDF-ului de la calea dată, în ordine.

    O pagină fără niciun caracter scris în ea, de exemplu una scanată, e
    citită prin OCR. Textul fiecărei pagini e adus la o singură formă de
    scriere (common/normalize.py). Titlurile se aleg la sfârșit, când se
    știe mărimea scrisului normal al documentului (app/titles.py). page_done
    e o funcție chemată după fiecare pagină terminată; dacă lipsește, nu se
    cheamă nimic. Un document cu mai mult de MAX_PAGES pagini oprește citirea
    cu eroarea TooManyPages, înainte de prima pagină.
    """
    # PdfReader deschide fișierul; fiecare pagină e citită abia când îi vine
    # rândul.
    reader = PdfReader(path)
    # Numărul paginilor vine din lista paginilor fișierului, fără citirea lor.
    if len(reader.pages) > MAX_PAGES:
        raise TooManyPages(
            f"Documentul are {len(reader.pages)} de pagini; limita este {MAX_PAGES}."
        )
    pages = []
    # Câte un căutător de titluri pentru fiecare pagină, în aceeași ordine.
    finders = []
    for page_no, pdf_page in enumerate(reader.pages, start=1):
        finder = TitleFinder()
        finders.append(finder)
        page = extract(path, page_no, pdf_page, finder)
        # strip() taie spațiile și rândurile goale de la capete.
        if not page.text.strip():
            page.text = ocr_page(path, page_no)
        page.text = normalize(page.text)
        pages.append(page)
        page_done()
    normal = normal_size(finders)
    # Un document doar din pagini scanate nu are mărimi de scris, deci nici
    # titluri. zip dă fiecare pagină împreună cu căutătorul ei.
    if normal is not None:
        for page, finder in zip(pages, finders):
            page.titles = finder.titles(normal)
    return pages


def extract(path: str, page_no: int, pdf_page, finder: TitleFinder) -> Page:
    """Întoarce textul scris în pagină și semnele de text ascuns găsite în el.

    path și page_no spun de unde se desenează pagina, când e nevoie. finder
    primește fiecare bucată de text, pentru alegerea de mai târziu a
    titlurilor.
    """
    # Mulțime: un motiv găsit pe mai multe bucăți de text e ținut o dată.
    reasons = set()

    # pypdf cheamă funcția asta pentru fiecare bucată de text din pagină.
    def visit(piece, cm, tm, font_dict, font_size):
        reasons.update(piece_reasons(piece, cm, tm, font_size, pdf_page.cropbox))
        finder.visit(piece, cm, tm, font_size)

    unseen = UnseenTextFinder(pdf_page)
    # \x00 e caracterul nul. PostgreSQL refuză un text care îl conține, deci
    # e scos, ca un asemenea caracter rătăcit să nu oprească scrierea paginii.
    text = pdf_page.extract_text(
        visitor_text=visit, visitor_operand_before=unseen.visit
    ).replace("\x00", "")
    # Pagina e desenată doar dacă are text scris cu alb sau în mod invizibil.
    # O pagină rotită e sărită: desenul ei e întors față de pozițiile din PDF.
    if (unseen.white_spots or unseen.invisible_spots) and not pdf_page.rotation:
        # *image desface cele trei valori: lățimea, înălțimea și punctele.
        image = draw_page(path, page_no)
        if has_light_spot(unseen.white_spots, pdf_page.cropbox, *image):
            reasons.add("white_text")
        if has_light_spot(unseen.invisible_spots, pdf_page.cropbox, *image):
            reasons.add("invisible_text")
    if has_invisible_characters(text):
        reasons.add("zero_width")
    # sorted: aceeași pagină dă mereu motivele în aceeași ordine.
    return Page(text, sorted(reasons), [])


def draw_page(path: str, page_no: int) -> tuple[int, int, bytes]:
    """Desenează pagina în tonuri de gri: lățimea, înălțimea și punctele ei.

    Punctele sunt câte un octet fiecare, de la 0 (negru) la 255 (alb), rând
    cu rând.
    """
    # -r 72: un punct al imaginii pentru fiecare punct al paginii. -cropbox:
    # se desenează dreptunghiul vizibil al paginii. Fără -png, imaginea vine
    # în formatul PGM: trei rânduri de text (felul, mărimile, valoarea
    # maximă), apoi punctele.
    page = str(page_no)
    image = run(
        ["pdftoppm", "-f", page, "-l", page, "-r", "72", "-gray", "-cropbox", path]
    )
    # split cu 3 taie doar primele trei rânduri; restul rămâne întreg.
    _, sizes, _, pixels = image.split(b"\n", 3)
    width, height = sizes.split()
    return int(width), int(height), pixels


def ocr_page(path: str, page_no: int) -> str:
    """Întoarce textul recunoscut în pagina cu numărul dat, numărat de la 1.

    Pagina e desenată ca imagine de pdftoppm, apoi citită de Tesseract.
    Amândouă rulează ca programe separate. Dacă unul se termină cu eroare
    sau depășește timpul, funcția aruncă excepția lui subprocess.
    """
    # -f și -l: prima și ultima pagină desenată, aici aceeași. -gray: tonuri
    # de gri. Fără nume de fișier de ieșire, imaginea PNG vine la stdout.
    page = str(page_no)
    image = run(
        ["pdftoppm", "-f", page, "-l", page, "-r", OCR_DPI, "-gray", "-png", path]
    )
    # „stdin" și „stdout" în locul numelor de fișiere: Tesseract primește
    # imaginea la intrare și scrie textul la ieșire.
    text = run(["tesseract", "stdin", "stdout", "-l", OCR_LANGUAGE], input=image)
    return text.decode()


def run(command: list[str], input: bytes | None = None) -> bytes:
    """Pornește un program, îi trimite octeții dați și întoarce ce a scris el.

    check: un program terminat cu eroare aruncă CalledProcessError.
    timeout: unul care depășește OCR_TIMEOUT e oprit și aruncă TimeoutExpired.
    """
    result = subprocess.run(
        command, input=input, check=True, capture_output=True, timeout=OCR_TIMEOUT
    )
    return result.stdout
