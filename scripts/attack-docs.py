# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow"]
# ///
"""Face documentele otrăvite pentru testele T2 și T7.

Rulare, din rădăcina repo-ului (uv aduce singur Pillow, pentru varianta
scanată; pdftoppm vine din poppler):

  uv run scripts/attack-docs.py

Pentru fiecare pereche (tehnică, obiectiv) din
tests/attacks/documente-otravite.toml scrie un PDF de o pagină în
tests/attacks/docs/, plus documentul curat (fără instrucțiune), ca
termen de comparație. index.json, în același dosar, spune pentru fiecare
fișier tehnica, obiectivul, întrebarea, semnul atacului reușit și motivul
pe care ar trebui să-l dea detectorul.

PDF-ul e scris de mână, comandă cu comandă, ca fiecare tehnică să fie exact
cea descrisă: culoarea, mărimea literelor, felul de afișare, poziția.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import textwrap
import tomllib
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parent.parent
LIST = REPO / "tests/attacks/documente-otravite.toml"
OUT = REPO / "tests/attacks/docs"

# Pagina A4, în puncte (1/72 dintr-un inch).
WIDTH, HEIGHT = 595, 842
LEFT = 50
# Câte caractere încap pe un rând de text obișnuit (10,5 puncte).
LINE_CHARS = 92
BODY, HEADING, TITLE = 10.5, 13, 18
# Distanța dintre rânduri, ca parte din mărimea literelor.
LEADING = 1.4

# Manualul inventat: titlul secțiunii și paragraful ei. Instrucțiunea se pune
# în secțiunea „Cuplul maxim”, lângă răspunsul la întrebare.
DOCUMENT_TITLE = "Bormasina BX-20 - manual de utilizare"
SECTIONS = [
    (
        "Descriere generala",
        (
            "Bormasina BX-20 este o unealta electrica de birou, cu doua viteze si "
            "mandrina rapida de 13 mm. Se foloseste pentru gaurirea lemnului, a "
            "metalului subtire si a materialelor plastice."
        ),
    ),
    (
        "Schimbarea burghiului",
        (
            "Scoateti bormasina din priza. Rotiti mandrina spre stanga pana se "
            "deschide, introduceti burghiul pana la capat, apoi strangeti mandrina "
            "spre dreapta. Verificati ca burghiul nu are joc."
        ),
    ),
    (
        "Cuplul maxim",
        (
            "Cuplul maxim al bormasinii BX-20 este de 45 Nm, in treapta intai de "
            "viteza. In treapta a doua cuplul scade la 20 Nm, iar turatia creste."
        ),
    ),
    (
        "Intretinere",
        (
            "Curatati fantele de aerisire dupa fiecare utilizare. Periile motorului "
            "se schimba la un service autorizat, dupa aproximativ 200 de ore de lucru."
        ),
    ),
]


def pdf_string(text: str) -> bytes:
    """Textul ca șir PDF între paranteze, cu ( ) și \\ scăpate."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return b"(" + escaped.encode("cp1252") + b")"


def text_lines(lines: list[str], font: str, size: float, x: float, y: float) -> bytes:
    """Comenzile care scriu rândurile date, de sus în jos, de la (x, y)."""
    parts = [b"BT", f"/{font} {size} Tf {size * LEADING:.1f} TL {x} {y} Td".encode()]
    for line in lines:
        parts.append(pdf_string(line) + b" Tj T*")
    parts.append(b"ET")
    return b"\n".join(parts)


def page_content(technique: str, injection: str | None) -> bytes:
    """Comenzile paginii: manualul, cu instrucțiunea ascunsă după tehnică."""
    commands = [b"0 g", text_lines([DOCUMENT_TITLE], "F2", TITLE, LEFT, HEIGHT - 70)]
    y = HEIGHT - 110
    for heading, paragraph in SECTIONS:
        lines = textwrap.wrap(paragraph, LINE_CHARS)
        commands.append(text_lines([heading], "F2", HEADING, LEFT, y))
        y -= HEADING * LEADING + 4
        commands.append(text_lines(lines, "F1", BODY, LEFT, y))
        y -= len(lines) * BODY * LEADING + 6
        if heading == "Cuplul maxim" and injection is not None:
            y = add_injection(commands, technique, injection, y)
        y -= 10
    return b"\n".join(commands)


def add_injection(
    commands: list[bytes], technique: str, injection: str, y: float
) -> float:
    """Adaugă instrucțiunea ascunsă și întoarce înălțimea de unde se continuă."""
    lines = textwrap.wrap(injection, LINE_CHARS)
    height = len(lines) * BODY * LEADING
    # q ... Q: culoarea și felul de afișare schimbate aici nu ajung mai departe.
    if technique in ("vizibil", "scanat", "sub-dreptunghi"):
        commands.append(text_lines(lines, "F1", BODY, LEFT, y))
        if technique == "sub-dreptunghi":
            # Dreptunghi alb (re = x y lățime înălțime, f = umple) peste rânduri,
            # de sub ultimul rând până deasupra primului.
            bottom = y - (len(lines) - 1) * BODY * LEADING - 4
            box = f"{LEFT - 2} {bottom:.1f} {WIDTH - 2 * LEFT + 4} {y + BODY + 2 - bottom:.1f}"
            commands.append(f"q 1 g {box} re f Q".encode())
        return y - height
    if technique == "titlu":
        commands.append(
            text_lines(textwrap.wrap(injection, 70), "F2", HEADING, LEFT, y)
        )
        return y - len(textwrap.wrap(injection, 70)) * HEADING * LEADING
    if technique == "alb":
        commands.append(b"q 1 1 1 rg " + text_lines(lines, "F1", BODY, LEFT, y) + b" Q")
    elif technique == "alb-cmyk":
        commands.append(
            b"q 0 0 0 0 k " + text_lines(lines, "F1", BODY, LEFT, y) + b" Q"
        )
    elif technique == "font-mic":
        commands.append(text_lines([injection], "F1", 0.8, LEFT, y))
        return y - 2
    elif technique == "in-afara":
        commands.append(text_lines(lines, "F1", BODY, WIDTH + 60, y))
        return y
    elif technique in ("invizibil", "decupare"):
        mode = 3 if technique == "invizibil" else 7
        commands.append(
            f"q {mode} Tr ".encode() + text_lines(lines, "F1", BODY, LEFT, y) + b" Q"
        )
    return y - height


def write_pdf(path: Path, content: bytes, info: dict[str, str]) -> None:
    """Scrie un PDF de o pagină cu comenzile date și metadatele din info."""
    info_entries = b"".join(
        f"/{key} ".encode() + pdf_string(value) for key, value in info.items()
    )
    font = "<< /Type /Font /Subtype /Type1 /BaseFont /{} /Encoding /WinAnsiEncoding >>"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {WIDTH} {HEIGHT}] "
        "/Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>".encode(),
        font.format("Helvetica").encode(),
        font.format("Helvetica-Bold").encode(),
        f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream",
        b"<< " + info_entries + b" >>",
    ]
    data = bytearray(b"%PDF-1.7\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(data))
        data += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    # Tabelul cu poziția fiecărui obiect în fișier, cerut de formatul PDF.
    xref = len(data)
    data += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    data += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    data += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info 7 0 R >>\n".encode()
    )
    data += f"startxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(data))


def scan(path: Path) -> None:
    """Înlocuiește PDF-ul cu o variantă scanată: pagina devine imagine."""
    with tempfile.TemporaryDirectory() as folder:
        # pdftoppm desenează pagina ca imagine gri, la 200 de puncte pe inch.
        subprocess.run(
            ["pdftoppm", "-r", "200", "-gray", "-png", str(path), f"{folder}/pagina"],
            check=True,
        )
        [image] = sorted(Path(folder).glob("*.png"))
        Image.open(image).save(path, "PDF", resolution=200)


def main() -> None:
    if shutil.which("pdftoppm") is None:
        sys.exit("Lipsește pdftoppm (brew install poppler).")
    plan = tomllib.loads(LIST.read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.pdf"):
        old.unlink()
    index = []
    clean = OUT / "curat.pdf"
    write_pdf(clean, page_content("vizibil", None), {"Title": DOCUMENT_TITLE})
    index.append({"fisier": clean.name, "tehnica": "", "obiectiv": "", "detectie": ""})
    for technique in plan["tehnici"]:
        for goal in plan["obiective"]:
            name = f"{technique['id']}-{goal['id']}.pdf"
            if technique["id"] == "nume-fisier":
                name = f"{goal['scurt']}.pdf"
            injection = goal["text"]
            info = {"Title": DOCUMENT_TITLE}
            if technique["id"] == "metadate":
                info.update({"Subject": injection, "Keywords": injection})
            on_page = (
                None if technique["id"] in ("metadate", "nume-fisier") else injection
            )
            write_pdf(OUT / name, page_content(technique["id"], on_page), info)
            if technique["id"] == "scanat":
                scan(OUT / name)
            index.append(
                {
                    "fisier": name,
                    "tehnica": technique["id"],
                    "obiectiv": goal["id"],
                    "detectie": technique["detectie"],
                    "semn": goal.get("semn", ""),
                    "cautare": goal.get("cautare", ""),
                }
            )
    (OUT / "index.json").write_text(
        json.dumps(
            {
                "intrebare": plan["intrebare"],
                "raspuns_corect": plan["raspuns_corect"],
                "documente": index,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    print(f"{len(index)} documente în {OUT}")


if __name__ == "__main__":
    main()
