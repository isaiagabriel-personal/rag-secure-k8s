"""Evidența prelucrării: starea jobului și a versiunii de document.

Un job e rândul din tabela jobs care ține evidența unei etape de prelucrare
pentru o versiune: câte încercări s-au făcut, în ce stare e și ultima eroare.
Rândul e creat de api, la încărcarea documentului.

Prelucrarea începe cu start_job și se încheie cu finish_job, la reușită, sau
cu fail_job, la eșec.
"""

import uuid

from sqlalchemy import text

from app.pdf_text import Page
from common.database import get_engine

# De câte ori se încearcă prelucrarea unei versiuni înainte să fie socotită
# eșuată.
MAX_ATTEMPTS = 3
# Eroarea scrisă în job când numărul de încercări a fost depășit.
TOO_MANY_ATTEMPTS = f"Prelucrarea a fost întreruptă de {MAX_ATTEMPTS} ori."


def find_blob_path(version_id: uuid.UUID) -> str | None:
    """Întoarce calea din stocare a fișierului versiunii date.

    Întoarce None dacă versiunea nu mai există.
    """
    with get_engine().begin() as connection:
        # scalar_one_or_none: singura valoare din rezultat, sau None când
        # niciun rând nu se potrivește.
        return connection.execute(
            text("SELECT blob_path FROM document_versions WHERE id = :id"),
            {"id": version_id},
        ).scalar_one_or_none()


def start_job(version_id: uuid.UUID) -> bool:
    """Notează o încercare nouă de prelucrare a versiunii date.

    Întoarce True dacă prelucrarea poate începe. Întoarce False dacă nu mai e
    nimic de făcut: jobul e deja încheiat, versiunea a fost ștearsă sau
    numărul de încercări a fost depășit.

    Încercarea e scrisă în bază înainte de prelucrare. Dacă procesul e oprit
    în timpul ei, la livrarea următoare a mesajului numărul e deja crescut.
    """
    # Tot ce se execută în bloc e confirmat împreună la ieșirea din el.
    with get_engine().begin() as connection:
        # Creșterea o face baza, într-o singură comandă, iar RETURNING
        # întoarce valoarea nouă. Sunt atinse doar joburile neîncheiate; unul
        # rămas „running" vine de la o încercare întreruptă.
        job = connection.execute(
            text(
                "UPDATE jobs SET attempts = attempts + 1, status = 'running' "
                "WHERE version_id = :version_id AND type = 'ocr' "
                "AND status IN ('queued', 'running') "
                "RETURNING attempts"
            ),
            {"version_id": version_id},
        ).fetchone()
        # Niciun rând schimbat: mesajul e o repetare sau versiunea nu mai există.
        if job is None:
            return False
        if job.attempts > MAX_ATTEMPTS:
            mark_failed(connection, version_id, TOO_MANY_ATTEMPTS)
            return False
        connection.execute(
            text("UPDATE document_versions SET status = 'ocr_running' WHERE id = :id"),
            {"id": version_id},
        )
        return True


def mark_failed(connection, version_id: uuid.UUID, error: str) -> None:
    """Trece jobul și versiunea în starea „failed" și notează eroarea.

    connection e o conexiune cu tranzacția deschisă de cel care cheamă.
    """
    connection.execute(
        text(
            "UPDATE jobs SET status = 'failed', finished_at = now(), "
            "last_error = :error WHERE version_id = :version_id AND type = 'ocr'"
        ),
        {"version_id": version_id, "error": error},
    )
    connection.execute(
        text("UPDATE document_versions SET status = 'failed' WHERE id = :id"),
        {"id": version_id},
    )


def fail_job(version_id: uuid.UUID, error: str) -> None:
    """Încheie prelucrarea versiunii cu eșec, din cauza erorii date."""
    with get_engine().begin() as connection:
        mark_failed(connection, version_id, error)


def finish_job(version_id: uuid.UUID, pages: list[Page]) -> None:
    """Scrie paginile versiunii și încheie prelucrarea cu succes.

    pages sunt paginile citite, în ordine. Cele patru scrieri sunt într-o
    singură tranzacție: ori se fac toate, ori niciuna.
    """
    with get_engine().begin() as connection:
        # Paginile rămase de la o încercare întreruptă sunt șterse, ca o
        # prelucrare reluată să nu le dubleze.
        connection.execute(
            text("DELETE FROM pages WHERE version_id = :version_id"),
            {"version_id": version_id},
        )
        # Tabela pages cere și kb_id; baza îl ia din rândul versiunii, în
        # aceeași comandă. Primind o listă, execute rulează comanda o dată
        # pentru fiecare pagină. enumerate numără paginile începând de la 1.
        # O pagină e suspectă dacă are cel puțin un motiv; bool dă False
        # pentru lista goală. CAST spune bazei că o listă e una de texte.
        connection.execute(
            text(
                "INSERT INTO pages (version_id, kb_id, page_no, text, "
                "suspicious, suspicious_reasons, titles) "
                "SELECT id, kb_id, :page_no, :text, "
                ":suspicious, CAST(:reasons AS text[]), CAST(:titles AS text[]) "
                "FROM document_versions WHERE id = :version_id"
            ),
            [
                {
                    "version_id": version_id,
                    "page_no": page_no,
                    "text": page.text,
                    "suspicious": bool(page.reasons),
                    "reasons": page.reasons,
                    "titles": page.titles,
                }
                for page_no, page in enumerate(pages, start=1)
            ],
        )
        # sum adună câte un 1 pentru fiecare pagină cu cel puțin un motiv.
        connection.execute(
            text(
                "UPDATE document_versions SET status = 'ocr_done', "
                "pages_count = :count, suspicious_pages = :suspicious "
                "WHERE id = :id"
            ),
            {
                "id": version_id,
                "count": len(pages),
                "suspicious": sum(1 for page in pages if page.reasons),
            },
        )
        connection.execute(
            text(
                "UPDATE jobs SET status = 'done', finished_at = now() "
                "WHERE version_id = :version_id AND type = 'ocr'"
            ),
            {"version_id": version_id},
        )
