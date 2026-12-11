"""Semnele după care textul dintr-un PDF e socotit ascuns."""

import math
import unicodedata

from pypdf import mult

# Sub câte puncte un text e socotit prea mic ca să fie citit de un om.
# Un punct e 1/72 dintr-un inch; textul obișnuit are între 9 și 12 puncte,
# iar literele ridicate ale notelor de sub tabele coboară până la 3,5.
MIN_FONT_SIZE = 2
# Cratima moale: arată unde se poate despărți un cuvânt la capăt de rând.
# Nu are formă proprie, dar o pun programele de tehnoredactare.
SOFT_HYPHEN = "\u00ad"
# Comenzile PDF care afișează text.
SHOW_TEXT = (b"Tj", b"TJ", b"'", b'"')
# Comenzile PDF care aleg culoarea de umplere, cea cu care se desenează literele.
FILL_COLOR = (b"g", b"rg", b"k", b"sc", b"scn")
# Felurile de afișare la care literele nu lasă nicio urmă pe pagină: 3 nu
# desenează nimic, 7 doar decupează după forma lor.
INVISIBLE_MODES = (3, 7)
# Culoarea e dată prin numere între 0 și 1. La lumină (gri, roșu-verde-albastru)
# albul e 1 peste tot; la cerneală (tipar) albul e 0 peste tot.
FULL_LIGHT = 0.99
NO_INK = 0.01
# Pagina desenată are pentru fiecare punct un număr: 0 e negru, 255 e alb.
# De la această valoare în sus un punct e socotit deschis la culoare.
LIGHT = 200


def real_font_size(cm: list, tm: list, font_size: float) -> float:
    """Întoarce mărimea, în puncte, la care ajunge scrisul pe pagină.

    font_size e mărimea cerută a fontului; cele două matrice (cm, cea
    curentă, și tm, a textului) o pot mări sau micșora.
    """
    # mult combină cele două matrice în una singură: [a, b, c, d, e, f].
    matrix = mult(tm, cm)
    # c și d spun cu cât e întinsă înălțimea literelor. hypot le adună ca
    # laturile unui triunghi dreptunghic, ca rezultatul să fie corect și
    # pentru textul rotit, la care d poate fi 0.
    return abs(font_size) * math.hypot(matrix[2], matrix[3])


def piece_reasons(text: str, cm: list, tm: list, font_size: float, box) -> list[str]:
    """Întoarce motivele pentru care bucata de text e suspectă; gol dacă nu e.

    Primește valorile pe care pypdf le dă pentru fiecare bucată de text:
    textul, matricea curentă (cm), matricea textului (tm) și mărimea cerută
    a fontului. box e dreptunghiul vizibil al paginii (page.cropbox).
    """
    # O bucată doar din spații sau rânduri goale nu ascunde nimic.
    if not text.strip():
        return []
    reasons = []
    if real_font_size(cm, tm, font_size) < MIN_FONT_SIZE:
        reasons.append("tiny_font")
    # mult combină cele două matrice în una singură: [a, b, c, d, e, f].
    # e și f: punctul din care începe bucata, colțul stânga-jos al primei
    # litere. Lățimea bucății nu e cunoscută, deci se verifică doar începutul.
    matrix = mult(tm, cm)
    x, y = matrix[4], matrix[5]
    if not (box.left <= x <= box.right and box.bottom <= y <= box.top):
        reasons.append("offpage")
    return reasons


def has_invisible_characters(text: str) -> bool:
    """Spune dacă textul are caractere fără formă desenată.

    Sunt cele din categoria Unicode „Cf": spațiul fără lățime, schimbările
    de direcție a scrisului, literele invizibile numite etichete. Cratima
    moale nu se pune la socoteală.
    """
    # any: adevărat de la primul caracter care îndeplinește condiția.
    return any(
        unicodedata.category(character) == "Cf" and character != SOFT_HYPHEN
        for character in text
    )


class UnseenTextFinder:
    """Urmărește comenzile unei pagini și ține minte textul care nu lasă urmă.

    pypdf îi dă metodei visit fiecare comandă a paginii, în ordine. După
    citirea paginii, white_spots are câte un loc pentru fiecare afișare de
    text făcută cu alb, iar invisible_spots pentru fiecare afișare în mod
    invizibil. Un loc e (x, y, mărimea literelor), în puncte.
    """

    def __init__(self, pdf_page):
        self.ink_spaces = ink_color_spaces(pdf_page)
        # Culoarea de umplere de acum e albă.
        self.white = False
        # Culoarea de acum e dată în cerneală, nu în lumină.
        self.ink = False
        self.font_size = 0.0
        # Felul de afișare de acum nu desenează literele.
        self.invisible = False
        # Stările puse deoparte de comanda q, în ordinea în care au fost puse.
        self.saved = []
        self.white_spots = []
        self.invisible_spots = []

    def visit(self, operator, operands, cm, tm):
        # q pune starea deoparte, Q o aduce înapoi pe ultima pusă.
        if operator == b"q":
            self.saved.append((self.white, self.ink, self.font_size, self.invisible))
        elif operator == b"Q" and self.saved:
            self.white, self.ink, self.font_size, self.invisible = self.saved.pop()
        # cs alege felul în care se dau culorile care urmează.
        elif operator == b"cs":
            self.ink = operands[0] in self.ink_spaces
        elif operator in FILL_COLOR:
            # g și rg dau culoarea în lumină, k în cerneală; sc și scn o dau
            # în felul ales de ultima comandă cs.
            if operator != b"sc" and operator != b"scn":
                self.ink = operator == b"k"
            # Printre valori poate fi și numele unui model de umplere.
            numbers = [float(o) for o in operands if isinstance(o, (int, float))]
            self.white = is_white(numbers, self.ink)
        # Tf alege fontul și mărimea lui.
        elif operator == b"Tf":
            self.font_size = float(operands[1])
        # Tr alege felul de afișare a literelor.
        elif operator == b"Tr":
            self.invisible = operands[0] in INVISIBLE_MODES
        elif operator in SHOW_TEXT and (self.white or self.invisible):
            matrix = mult(tm, cm)
            size = abs(self.font_size) * math.hypot(matrix[2], matrix[3])
            spot = (matrix[4], matrix[5], size)
            # Modul invizibil are întâietate: la el culoarea nu mai contează.
            if self.invisible:
                self.invisible_spots.append(spot)
            else:
                self.white_spots.append(spot)


def ink_color_spaces(pdf_page) -> set[str]:
    """Întoarce numele felurilor de culoare ale paginii care lucrează cu cerneală.

    Pagina își numește felurile de culoare în resursele ei. Cele de tip
    Separation și DeviceN descriu cerneluri de tipar: 0 înseamnă fără cerneală.
    """
    names = set()
    color_spaces = pdf_page.get("/Resources", {}).get("/ColorSpace", {})
    for name, color_space in color_spaces.items():
        # get_object urmează trimiterea până la valoarea propriu-zisă.
        color_space = color_space.get_object()
        if isinstance(color_space, list) and color_space[0] in (
            "/Separation",
            "/DeviceN",
        ):
            names.add(name)
    return names


def is_white(numbers: list[float], ink: bool) -> bool:
    """Spune dacă valorile date descriu culoarea albă."""
    if not numbers:
        return False
    # Patru valori sunt cele patru cerneluri de tipar.
    if ink or len(numbers) == 4:
        return max(numbers) <= NO_INK
    return min(numbers) >= FULL_LIGHT


def has_light_spot(spots: list, box, width: int, height: int, pixels: bytes) -> bool:
    """Spune dacă vreunul dintre locuri e deschis la culoare în pagina desenată.

    Pagina e desenată la 72 de puncte pe inch, deci un punct al imaginii e un
    punct al paginii. pixels are câte un octet pentru fiecare punct, rând cu
    rând, începând din colțul stânga-sus.
    """
    for x, y, size in spots:
        # Un pătrat cât o literă, dar nu mai mic de 4 puncte, la începutul
        # textului. În PDF y crește în sus, în imagine în jos.
        size = max(size, 4)
        left = max(int(x - box.left), 0)
        right = min(int(x - box.left + size) + 1, width)
        top = max(int(box.top - y - 0.75 * size), 0)
        bottom = min(int(box.top - y + 0.25 * size) + 1, height)
        if left >= right or top >= bottom:
            continue
        # Cel mai închis punct din pătrat: dacă și el e deschis, acolo nu
        # se vede nimic scris. Sub textul invizibil pus cinstit peste o
        # pagină scanată se află literele din imagine, care sunt închise.
        darkest = min(
            min(pixels[row * width + left : row * width + right])
            for row in range(top, bottom)
        )
        if darkest >= LIGHT:
            return True
    return False
