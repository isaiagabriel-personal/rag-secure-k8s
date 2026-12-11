"""Recunoașterea titlurilor dintr-un PDF după mărimea scrisului."""

from collections import Counter

from pypdf import mult

from app.hidden_text import real_font_size
from common.normalize import normalize

# O mărime e socotită răspândită dacă e cea mai folosită pe cel puțin o pagină
# din atâtea. Sub acest prag stau mărimile câtorva pagini aparte: coperta, o
# schemă mare.
COMMON_SHARE = 5
# Două rânduri țin de aceeași trecere dacă stau la cel mult atâtea înălțimi
# de literă unul de altul. Rândurile aceluiași titlu sunt lipite; antetul
# paginii e departe de titlul de sub el.
NEAR = 2
# Un text mai lung de atât, chiar scris mare, e un paragraf, nu un titlu.
MAX_TITLE = 200


class TitleFinder:
    """Adună textul unei pagini în treceri: bucăți vecine cu aceeași mărime."""

    def __init__(self):
        # Fiecare trecere: mărimea scrisului, înălțimea pe pagină a ultimului
        # ei rând și textul adunat.
        self.runs = []

    def visit(self, piece: str, cm: list, tm: list, font_size: float) -> None:
        """Primește o bucată de text, cu valorile date de pypdf pentru ea."""
        # Spațiile și sfârșiturile de rând se lipesc la trecerea în curs, ca
        # un titlu pe două rânduri să-și păstreze despărțirea dintre cuvinte.
        if not piece.strip():
            if self.runs:
                self.runs[-1][2] += piece
            return
        # round: 11,04 și 10,98 sunt aceeași mărime, scrisă cu mici abateri.
        size = round(real_font_size(cm, tm, font_size), 1)
        # Al șaselea număr al matricei e înălțimea la care începe bucata.
        y = mult(tm, cm)[5]
        last = self.runs[-1] if self.runs else None
        if last and last[0] == size and abs(y - last[1]) <= NEAR * size:
            last[1] = y
            last[2] += piece
        else:
            self.runs.append([size, y, piece])

    def main_size(self) -> float | None:
        """Întoarce mărimea cu care sunt scrise cele mai multe caractere.

        None la o pagină fără text scris, de exemplu una scanată.
        """
        # Counter numără: aici adună, pentru fiecare mărime, câte caractere
        # sunt scrise cu ea.
        characters = Counter()
        for size, _, text in self.runs:
            characters[size] += len(text)
        # most_common(1) dă perechea (mărime, număr) cu numărul cel mai mare.
        return characters.most_common(1)[0][0] if characters else None

    def titles(self, normal: float) -> list[str]:
        """Întoarce trecerile scurte scrise mai mare decât scrisul normal."""
        found = []
        for size, _, text in self.runs:
            # normalize lipește cuvântul rupt la capăt de rând; split și join
            # pun titlul pe un singur rând, cu câte un spațiu între cuvinte.
            title = " ".join(normalize(text).split())
            # Un titlu are cel puțin o literă: „>” dintr-o schemă nu e titlu.
            has_letter = any(character.isalpha() for character in title)
            if size > normal and len(title) <= MAX_TITLE and has_letter:
                found.append(title)
        return found


def normal_size(finders: list[TitleFinder]) -> float | None:
    """Întoarce mărimea scrisului normal al documentului.

    Scrisul normal e cea mai mare dintre mărimile răspândite. Notele,
    tabelele și bibliografia sunt și ele răspândite, dar mai mici decât
    textul. None dacă documentul nu are nicio pagină cu text scris.
    """
    # Pentru fiecare mărime, pe câte pagini e ea cea mai folosită.
    pages = Counter()
    for finder in finders:
        size = finder.main_size()
        if size is not None:
            pages[size] += 1
    if not pages:
        return None
    enough = sum(pages.values()) / COMMON_SHARE
    return max(size for size, count in pages.items() if count >= enough)
