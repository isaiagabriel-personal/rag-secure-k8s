"""Citirea textului din paginile unui PDF: scris în pagină sau scanat."""

import subprocess

from pypdf import PdfReader

from common.normalize import normalize

# Limba pe care o caută Tesseract: „ron" e modelul pentru română.
OCR_LANGUAGE = "ron"
# Rezoluția la care e desenată pagina, în puncte pe inch; text, fiindcă e
# dată ca argument unui program.
OCR_DPI = "300"
# Câte secunde are voie să dureze fiecare dintre cele două programe.
OCR_TIMEOUT = 60


def read_pages(path: str, page_done=lambda: None) -> list[str]:
    """Întoarce textul fiecărei pagini a PDF-ului de la calea dată, în ordine.

    O pagină fără niciun caracter scris în ea, de exemplu una scanată, e
    citită prin OCR. Textul fiecărei pagini e adus la o singură formă de
    scriere (common/normalize.py). page_done e o funcție chemată după fiecare pagină
    terminată; dacă lipsește, nu se cheamă nimic.
    """
    # PdfReader deschide fișierul; fiecare pagină e citită abia când îi vine
    # rândul.
    reader = PdfReader(path)
    pages = []
    for page_no, page in enumerate(reader.pages, start=1):
        # \x00 e caracterul nul. PostgreSQL refuză un text care îl conține,
        # deci e scos, ca un asemenea caracter rătăcit să nu oprească scrierea
        # paginii.
        text = page.extract_text().replace("\x00", "")
        # strip() taie spațiile și rândurile goale de la capete.
        if not text.strip():
            text = ocr_page(path, page_no)
        pages.append(normalize(text))
        page_done()
    return pages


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
