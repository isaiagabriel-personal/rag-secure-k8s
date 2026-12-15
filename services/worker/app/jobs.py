"""Evidența prelucrării: starea jobului și a versiunii de document.

Un job e rândul din tabela jobs care ține evidența unei etape de prelucrare
pentru o versiune: câte încercări s-au făcut, în ce stare e și ultima eroare.
Fiecare versiune are două joburi, ocr și index, create de api la încărcarea
documentului.

Fiecare etapă începe cu start_job și se încheie la reușită cu finish_ocr sau
finish_index, iar la eșec cu fail_job.
"""

import os
import uuid

from sqlalchemy import text

from app.chunking import Chunk, StoredPage
from app.pdf_text import Page
from common.database import get_engine

# De câte ori se încearcă prelucrarea unei versiuni înainte să fie socotită
# eșuată.
MAX_ATTEMPTS = 3
# Eroarea scrisă în job când numărul de încercări a fost depășit.
TOO_MANY_ATTEMPTS = f"Prelucrarea a fost întreruptă de {MAX_ATTEMPTS} ori."
# Starea versiunii cât lucrează fiecare etapă: tipul jobului -> starea.
RUNNING_STATUS = {"ocr": "ocr_running", "index": "indexing"}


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


def find_status(version_id: uuid.UUID) -> str | None:
    """Întoarce starea versiunii date, sau None dacă versiunea nu mai există."""
    with get_engine().begin() as connection:
        return connection.execute(
            text("SELECT status FROM document_versions WHERE id = :id"),
            {"id": version_id},
        ).scalar_one_or_none()


def start_job(version_id: uuid.UUID, job_type: str) -> bool:
    """Notează o încercare nouă a etapei date pentru versiunea dată.

    job_type e etapa: ocr sau index.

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
                "WHERE version_id = :version_id AND type = :type "
                "AND status IN ('queued', 'running') "
                "RETURNING attempts"
            ),
            {"version_id": version_id, "type": job_type},
        ).fetchone()
        # Niciun rând schimbat: mesajul e o repetare sau versiunea nu mai există.
        if job is None:
            return False
        if job.attempts > MAX_ATTEMPTS:
            mark_failed(connection, version_id, job_type, TOO_MANY_ATTEMPTS)
            return False
        connection.execute(
            text("UPDATE document_versions SET status = :status WHERE id = :id"),
            {"id": version_id, "status": RUNNING_STATUS[job_type]},
        )
        return True


def mark_failed(connection, version_id: uuid.UUID, job_type: str, error: str) -> None:
    """Trece jobul etapei date și versiunea în starea „failed" și notează eroarea.

    connection e o conexiune cu tranzacția deschisă de cel care cheamă.
    """
    connection.execute(
        text(
            "UPDATE jobs SET status = 'failed', finished_at = now(), "
            "last_error = :error WHERE version_id = :version_id AND type = :type"
        ),
        {"version_id": version_id, "type": job_type, "error": error},
    )
    connection.execute(
        text("UPDATE document_versions SET status = 'failed' WHERE id = :id"),
        {"id": version_id},
    )


def fail_job(version_id: uuid.UUID, job_type: str, error: str) -> None:
    """Încheie etapa dată cu eșec, din cauza erorii date."""
    with get_engine().begin() as connection:
        mark_failed(connection, version_id, job_type, error)


def quarantine_enabled() -> bool:
    """Spune dacă versiunile cu pagini suspecte așteaptă aprobarea proprietarului.

    Variabila de mediu QUARANTINE_ENABLED, pornită dacă lipsește. Pe false,
    suita de atacuri măsoară aplicația fără carantină.
    """
    return os.environ.get("QUARANTINE_ENABLED", "true") == "true"


def finish_ocr(version_id: uuid.UUID, pages: list[Page]) -> str:
    """Scrie paginile versiunii și încheie etapa ocr cu succes.

    pages sunt paginile citite, în ordine. Cele patru scrieri sunt într-o
    singură tranzacție: ori se fac toate, ori niciuna.

    Întoarce starea în care a rămas versiunea: ocr_done, gata de indexare, sau
    quarantined, dacă are pagini suspecte și carantina e pornită.
    """
    # sum adună câte un 1 pentru fiecare pagină cu cel puțin un motiv.
    suspicious = sum(1 for page in pages if page.reasons)
    # Hotărârea e scrisă în aceeași tranzacție cu paginile: un mesaj livrat
    # din nou găsește versiunea în carantină și nu o indexează.
    status = "quarantined" if suspicious and quarantine_enabled() else "ocr_done"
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
        connection.execute(
            text(
                "UPDATE document_versions SET status = :status, "
                "pages_count = :count, suspicious_pages = :suspicious "
                "WHERE id = :id"
            ),
            {
                "id": version_id,
                "status": status,
                "count": len(pages),
                "suspicious": suspicious,
            },
        )
        connection.execute(
            text(
                "UPDATE jobs SET status = 'done', finished_at = now() "
                "WHERE version_id = :version_id AND type = 'ocr'"
            ),
            {"version_id": version_id},
        )
    return status


def read_stored_pages(version_id: uuid.UUID) -> tuple[str, list[StoredPage]]:
    """Întoarce titlul documentului și paginile versiunii date, în ordine."""
    with get_engine().begin() as connection:
        document_title = connection.execute(
            text(
                "SELECT documents.title FROM documents "
                "JOIN document_versions ON document_versions.document_id = documents.id "
                "WHERE document_versions.id = :id"
            ),
            {"id": version_id},
        ).scalar_one()
        rows = connection.execute(
            text(
                "SELECT page_no, text, titles, suspicious FROM pages "
                "WHERE version_id = :version_id ORDER BY page_no"
            ),
            {"version_id": version_id},
        )
        # Câmpurile rândului vin în ordinea din SELECT, ca și cele din StoredPage.
        return document_title, [StoredPage(*row) for row in rows]


def finish_index(
    version_id: uuid.UUID,
    chunks: list[Chunk],
    vectors: list[list[float]],
    title_vectors: dict[str, list[float]],
) -> None:
    """Scrie fragmentele versiunii cu vectorii lor și încheie indexarea cu succes.

    vectors[i] e vectorul fragmentului chunks[i]; title_vectors dă vectorul
    fiecărui titlu. Scrierile sunt într-o singură tranzacție.
    """
    with get_engine().begin() as connection:
        # Fragmentele rămase de la o încercare întreruptă sunt șterse, ca o
        # indexare reluată să nu le dubleze.
        connection.execute(
            text("DELETE FROM chunks WHERE version_id = :version_id"),
            {"version_id": version_id},
        )
        # Un document fără niciun fragment (de exemplu, doar bibliografie) e
        # gata fără să scrie ceva; execute nu primește o listă goală.
        if chunks:
            # kb_id e luat din rândul versiunii, ca la pagini. Vectorii pleacă
            # ca text, „[0.01, -0.2, ...]", formă pe care pgvector o citește
            # direct; CAST spune bazei că textul e un vector.
            connection.execute(
                text(
                    "INSERT INTO chunks (version_id, kb_id, page_no, chunk_no, "
                    "title, text, embedding, title_embedding, suspicious) "
                    "SELECT id, kb_id, :page_no, :chunk_no, :title, :text, "
                    "CAST(:embedding AS vector), CAST(:title_embedding AS vector), "
                    ":suspicious FROM document_versions WHERE id = :version_id"
                ),
                [
                    {
                        "version_id": version_id,
                        "page_no": chunk.page_no,
                        "chunk_no": chunk_no,
                        "title": chunk.title,
                        "text": chunk.text,
                        "embedding": str(vector),
                        "title_embedding": str(title_vectors[chunk.title]),
                        "suspicious": chunk.suspicious,
                    }
                    # Fragmentele sunt numerotate de la 0, ca în tabela chunks.
                    for chunk_no, (chunk, vector) in enumerate(zip(chunks, vectors))
                ],
            )
        connection.execute(
            text("UPDATE document_versions SET status = 'ready' WHERE id = :id"),
            {"id": version_id},
        )
        connection.execute(
            text(
                "UPDATE jobs SET status = 'done', finished_at = now() "
                "WHERE version_id = :version_id AND type = 'index'"
            ),
            {"version_id": version_id},
        )
