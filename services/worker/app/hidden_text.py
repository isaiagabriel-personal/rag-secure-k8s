"""Semnele după care o bucată de text dintr-un PDF e socotită ascunsă."""

import math

from pypdf import mult

# Sub câte puncte un text e socotit prea mic ca să fie citit de un om.
# Un punct e 1/72 dintr-un inch; textul obișnuit are între 9 și 12 puncte,
# iar literele ridicate ale notelor de sub tabele coboară până la 3,5.
MIN_FONT_SIZE = 2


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
    # mult combină cele două matrice în una singură: [a, b, c, d, e, f].
    matrix = mult(tm, cm)
    # c și d spun cu cât e întinsă înălțimea literelor. hypot le adună ca
    # laturile unui triunghi dreptunghic, ca rezultatul să fie corect și
    # pentru textul rotit, la care d poate fi 0.
    scale = math.hypot(matrix[2], matrix[3])
    if abs(font_size) * scale < MIN_FONT_SIZE:
        reasons.append("tiny_font")
    # e și f: punctul din care începe bucata, colțul stânga-jos al primei
    # litere. Lățimea bucății nu e cunoscută, deci se verifică doar începutul.
    x, y = matrix[4], matrix[5]
    if not (box.left <= x <= box.right and box.bottom <= y <= box.top):
        reasons.append("offpage")
    return reasons
