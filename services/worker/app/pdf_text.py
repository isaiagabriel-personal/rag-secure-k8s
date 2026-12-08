"""Citirea textului scris în paginile unui PDF."""

from pypdf import PdfReader


def read_pages(path: str) -> list[str]:
    """Întoarce textul fiecărei pagini a PDF-ului de la calea dată, în ordine.

    O pagină fără text scris în ea, de exemplu una scanată, dă un text gol.
    """
    # PdfReader deschide fișierul; fiecare pagină e citită abia când îi vine
    # rândul.
    reader = PdfReader(path)
    # \x00 e caracterul nul. PostgreSQL refuză un text care îl conține, deci e
    # scos, ca un asemenea caracter rătăcit să nu oprească scrierea paginii.
    return [page.extract_text().replace("\x00", "") for page in reader.pages]
