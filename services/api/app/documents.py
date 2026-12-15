"""Rutele documentelor."""

import hashlib
import logging
import re
import tempfile
import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import Connection, Row, text
from sqlalchemy.exc import IntegrityError
from starlette.background import BackgroundTask

from app.access import user_transaction
from app.auth import current_user
from app.knowledge_bases import check_role
from app.messages import open_queue
from app.storage import get_blob_store

# Grupul rutelor din acest fișier; app/main.py îl adaugă la aplicație.
router = APIRouter()

# Prin el ajung erorile în jurnalul podului (kubectl logs).
log = logging.getLogger(__name__)

# Primii octeți ai oricărui fișier PDF.
PDF_START = b"%PDF-"
# Lungimea maximă a titlului unui document.
MAX_TITLE_LENGTH = 200
# Numele regulii din baza de date care refuză a doua oară aceeași amprentă în
# aceeași bază de cunoștințe (migrarea 0007).
DUPLICATE_RULE = "document_versions_kb_sha256_key"
DUPLICATE_REFUSAL = "Fișierul există deja în această bază de cunoștințe."
# Același răspuns pentru un document care nu există și pentru unul la care
# contul nu are acces, ca un străin să nu poată afla ce identificatori există.
DOCUMENT_NOT_FOUND = "Documentul nu există."
VERSION_NOT_FOUND = "Versiunea nu există."
NOT_QUARANTINED = "Documentul nu e în carantină."
# Câți octeți pleacă deodată când un fișier e trimis browserului.
CHUNK_BYTES = 1024 * 1024


def storage_of(connection: Connection, user: Row) -> tuple[int, int]:
    """Întoarce câți octeți ocupă fișierele încărcate de cont și limita lui.

    Se numără doar versiunile din bazele în care contul e încă membru: pe
    celelalte Row-Level Security nu i le arată.
    """
    # Fără coalesce, suma peste niciun rând ar fi NULL, nu 0.
    used_bytes = connection.execute(
        text(
            "SELECT coalesce(sum(size_bytes), 0) FROM document_versions "
            "WHERE uploaded_by = :user_id"
        ),
        {"user_id": user.id},
    ).scalar()
    limit_bytes = connection.execute(
        text("SELECT storage_limit_bytes FROM users WHERE id = :id"),
        {"id": user.id},
    ).scalar()
    return used_bytes, limit_bytes


@router.get("/api/storage")
def read_storage(user: Row = Depends(current_user)):
    """Întoarce spațiul folosit de fișierele încărcate de cont și limita lui."""
    with user_transaction(user) as connection:
        used_bytes, limit_bytes = storage_of(connection, user)
    return {"used_bytes": used_bytes, "limit_bytes": limit_bytes}


# UploadFile: fișierul trimis în câmpul „file" al formularului. FastAPI l-a
# primit deja și l-a scris în dosarul temporar /tmp; file.file e acel fișier,
# deschis, din care se citește bucată cu bucată.
@router.post("/api/knowledge-bases/{kb_id}/documents", status_code=201)
def upload_document(
    kb_id: uuid.UUID, file: UploadFile, user: Row = Depends(current_user)
):
    """Primește un PDF, îl păstrează și îl trimite la prelucrare.

    Au voie proprietarul bazei, editorii ei și administratorii. Fișierul e
    scris în stocare, apoi sunt create rândurile lui în baza de date, apoi
    pleacă mesajul către worker. Dacă un pas eșuează, cei de dinainte sunt
    desfăcuți și fișierul trebuie încărcat din nou.
    """
    with user_transaction(user) as connection:
        check_role(
            connection,
            kb_id,
            user,
            {"owner", "editor"},
            "Doar proprietarul și editorii pot încărca documente.",
        )
    # Un fișier gol e refuzat tot aici.
    if file.file.read(len(PDF_START)) != PDF_START:
        raise HTTPException(415, "Fișierul nu este un PDF.")
    # seek(0): citirea reîncepe de la primul octet.
    file.file.seek(0)
    # Amprenta SHA-256, ca text de 64 de caractere. file_digest citește
    # fișierul bucată cu bucată.
    sha256 = hashlib.file_digest(file.file, "sha256").hexdigest()
    # Conexiunea la bază e ținută doar cât durează întrebările; scrierea în
    # stocare, care poate dura, se face fără ea.
    with user_transaction(user) as connection:
        duplicate = connection.execute(
            text(
                "SELECT 1 FROM document_versions "
                "WHERE kb_id = :kb_id AND sha256 = :sha256"
            ),
            {"kb_id": kb_id, "sha256": sha256},
        ).fetchone()
        if duplicate is not None:
            raise HTTPException(409, DUPLICATE_REFUSAL)
        used_bytes, limit_bytes = storage_of(connection, user)
    # file.size: mărimea fișierului, numărată de FastAPI la primire.
    if used_bytes + file.size > limit_bytes:
        raise HTTPException(413, "Ai depășit spațiul contului.")

    # Identificatorii sunt generați aici, nu de baza de date, fiindcă din ei
    # e alcătuită calea fișierului, înainte ca rândurile să existe.
    document_id = uuid.uuid4()
    version_id = uuid.uuid4()
    # Calea e făcută doar din identificatori. Numele fișierului, ales de cine
    # încarcă, nu intră în ea.
    blob_path = f"{kb_id}/{document_id}/{version_id}.pdf"
    # Numele fișierului rămâne doar titlul documentului.
    title = (file.filename or "Document")[:MAX_TITLE_LENGTH]

    # Pasul 1: fișierul în stocare.
    store = get_blob_store()
    file.file.seek(0)
    try:
        store.save(blob_path, file.file)
    except Exception as error:
        log.exception("Fișierul nu a putut fi scris în stocare.")
        raise HTTPException(
            503, "Stocarea de fișiere nu răspunde. Încearcă din nou."
        ) from error

    # Pasul 2: rândurile, într-o singură tranzacție: ori toate trei, ori niciunul.
    try:
        with user_transaction(user) as connection:
            connection.execute(
                text(
                    "INSERT INTO documents (id, kb_id, title) "
                    "VALUES (:id, :kb_id, :title)"
                ),
                {"id": document_id, "kb_id": kb_id, "title": title},
            )
            connection.execute(
                text(
                    "INSERT INTO document_versions "
                    "(id, document_id, kb_id, blob_path, sha256, size_bytes, "
                    "uploaded_by) "
                    "VALUES (:id, :document_id, :kb_id, :blob_path, :sha256, "
                    ":size_bytes, :uploaded_by)"
                ),
                {
                    "id": version_id,
                    "document_id": document_id,
                    "kb_id": kb_id,
                    "blob_path": blob_path,
                    "sha256": sha256,
                    "size_bytes": file.size,
                    "uploaded_by": user.id,
                },
            )
            # Joburile: evidența celor două etape de prelucrare, scoaterea
            # textului și indexarea. A doua așteaptă până se încheie prima.
            connection.execute(
                text(
                    "INSERT INTO jobs (type, version_id, kb_id) "
                    "VALUES ('ocr', :version_id, :kb_id), "
                    "('index', :version_id, :kb_id)"
                ),
                {"version_id": version_id, "kb_id": kb_id},
            )
    except Exception as error:
        store.delete(blob_path)
        # Același fișier a fost încărcat în aceeași bază între verificarea de
        # mai sus și inserare; l-a refuzat regula UNIQUE.
        if (
            isinstance(error, IntegrityError)
            and error.orig.diag.constraint_name == DUPLICATE_RULE
        ):
            raise HTTPException(409, DUPLICATE_REFUSAL) from error
        raise

    # Pasul 3: mesajul către worker, trimis după ce rândurile sunt confirmate,
    # ca workerul să le găsească.
    try:
        queue = open_queue()
        try:
            queue.publish("ingest", {"version_id": str(version_id)})
        finally:
            queue.close()
    except Exception as error:
        log.exception("Mesajul de prelucrare nu a putut fi trimis.")
        with user_transaction(user) as connection:
            # Odată cu documentul, baza îi șterge versiunea și jobul
            # (ON DELETE CASCADE).
            connection.execute(
                text("DELETE FROM documents WHERE id = :id"), {"id": document_id}
            )
        store.delete(blob_path)
        raise HTTPException(
            503, "Documentul nu a putut fi trimis la prelucrare. Încarcă-l din nou."
        ) from error

    return {
        "document_id": str(document_id),
        "version_id": str(version_id),
        "status": "uploaded",
    }


@router.get("/api/knowledge-bases/{kb_id}/documents")
def list_documents(kb_id: uuid.UUID, user: Row = Depends(current_user)):
    """Întoarce documentele unei baze de cunoștințe, cu ultima lor versiune.

    Au voie toți membrii bazei, oricare le-ar fi rolul, și administratorii.
    Cele mai noi documente sunt primele.
    """
    with user_transaction(user) as connection:
        check_role(connection, kb_id, user, {"owner", "editor", "reader"}, "")
        # DISTINCT ON (d.id) păstrează un singur rând pe document: primul în
        # ordinea dată, adică versiunea cea mai nouă.
        rows = connection.execute(
            text(
                "SELECT * FROM ("
                "SELECT DISTINCT ON (d.id) d.id, d.title, d.created_at, "
                "v.id AS version_id, v.status, v.pages_count, v.suspicious_pages, "
                # Paginile suspecte, cu motivele lor, ca listă JSON în ordinea
                # paginilor; COALESCE dă o listă goală când nu e niciuna.
                "COALESCE((SELECT json_agg(json_build_object("
                "'page_no', p.page_no, 'reasons', p.suspicious_reasons) "
                "ORDER BY p.page_no) FROM pages p "
                "WHERE p.version_id = v.id AND p.suspicious), '[]') AS flagged "
                "FROM documents d JOIN document_versions v ON v.document_id = d.id "
                "WHERE d.kb_id = :kb_id "
                "ORDER BY d.id, v.created_at DESC"
                ") latest ORDER BY created_at DESC"
            ),
            {"kb_id": kb_id},
        ).fetchall()
    return {
        "documents": [
            {
                "id": str(row.id),
                "title": row.title,
                "created_at": row.created_at,
                "version": {
                    "id": str(row.version_id),
                    "status": row.status,
                    "pages_count": row.pages_count,
                    "suspicious_pages": row.suspicious_pages,
                    "flagged_pages": row.flagged,
                },
            }
            for row in rows
        ]
    }


@router.get("/api/documents/{document_id}")
def read_document(document_id: uuid.UUID, user: Row = Depends(current_user)):
    """Întoarce un document și starea prelucrării fiecărei versiuni a lui.

    Au voie toți membrii bazei de cunoștințe din care face parte documentul,
    oricare le-ar fi rolul, și administratorii.
    """
    with user_transaction(user) as connection:
        document = connection.execute(
            text("SELECT id, kb_id, title, created_at FROM documents WHERE id = :id"),
            {"id": document_id},
        ).fetchone()
        if document is None:
            raise HTTPException(404, DOCUMENT_NOT_FOUND)
        try:
            # Toate rolurile sunt admise, deci check_role refuză doar un cont
            # care nu e membru. Mesajul de refuz pentru un rol neadmis nu
            # ajunge să fie folosit.
            check_role(
                connection, document.kb_id, user, {"owner", "editor", "reader"}, ""
            )
        except HTTPException as error:
            raise HTTPException(404, DOCUMENT_NOT_FOUND) from error
        versions = connection.execute(
            text(
                "SELECT id, status, size_bytes, pages_count, suspicious_pages, "
                "created_at FROM document_versions "
                "WHERE document_id = :document_id ORDER BY created_at"
            ),
            {"document_id": document_id},
        ).fetchall()
    # Calea din stocare, amprenta și mesajul de eroare al prelucrării rămân
    # în baza de date; răspunsul nu le conține. FastAPI scrie datele
    # calendaristice ca text, în forma 2026-12-07T13:05:47.440367+00:00.
    return {
        "id": str(document.id),
        "kb_id": str(document.kb_id),
        "title": document.title,
        "created_at": document.created_at,
        "versions": [
            {
                "id": str(version.id),
                "status": version.status,
                "size_bytes": version.size_bytes,
                "pages_count": version.pages_count,
                "suspicious_pages": version.suspicious_pages,
                "created_at": version.created_at,
            }
            for version in versions
        ],
    }


@router.post("/api/versions/{version_id}/retry")
def retry_version(version_id: uuid.UUID, user: Row = Depends(current_user)):
    """Reia prelucrarea unei versiuni eșuate.

    Au voie proprietarul bazei, editorii ei și administratorii. Etapa
    încheiată înainte de eșec nu se mai face o dată: dacă textul a fost
    scos, workerul face doar indexarea.
    """
    with user_transaction(user) as connection:
        version = connection.execute(
            text("SELECT kb_id FROM document_versions WHERE id = :id"),
            {"id": version_id},
        ).fetchone()
        if version is None:
            raise HTTPException(404, VERSION_NOT_FOUND)
        try:
            check_role(
                connection,
                version.kb_id,
                user,
                {"owner", "editor"},
                "Doar proprietarul și editorii pot relua prelucrarea.",
            )
        except HTTPException as error:
            # Un cont care nu e membru nu află că versiunea există.
            if error.status_code == 404:
                raise HTTPException(404, VERSION_NOT_FOUND) from error
            raise
        # Starea de la care pornește workerul: ocr_done dacă textul a fost
        # deja scos, altfel uploaded.
        ocr_done = connection.execute(
            text(
                "SELECT 1 FROM jobs WHERE version_id = :id "
                "AND type = 'ocr' AND status = 'done'"
            ),
            {"id": version_id},
        ).fetchone()
        status = "ocr_done" if ocr_done else "uploaded"
        # Condiția status = 'failed' face ca, la două cereri simultane, doar
        # prima să schimbe rândul; a doua nu mai găsește o versiune eșuată.
        retried = connection.execute(
            text(
                "UPDATE document_versions SET status = :status "
                "WHERE id = :id AND status = 'failed' RETURNING id"
            ),
            {"id": version_id, "status": status},
        ).fetchone()
        if retried is None:
            raise HTTPException(409, "Doar o prelucrare eșuată poate fi reluată.")
        # Jobul eșuat primește din nou toate încercările.
        connection.execute(
            text(
                "UPDATE jobs SET status = 'queued', attempts = 0, "
                "last_error = NULL, finished_at = NULL "
                "WHERE version_id = :id AND status = 'failed'"
            ),
            {"id": version_id},
        )

    # Mesajul pleacă după ce schimbările sunt confirmate, ca workerul să le
    # găsească.
    send_to_worker(user, version_id)
    return {"version_id": str(version_id), "status": status}


def send_to_worker(user: Row, version_id: uuid.UUID) -> None:
    """Pune în coada ingest mesajul care pornește prelucrarea versiunii date.

    Dacă mesajul nu pleacă, versiunea e marcată eșuată, ca proprietarul să o
    poată relua, iar cererea primește 503.
    """
    try:
        queue = open_queue()
        try:
            queue.publish("ingest", {"version_id": str(version_id)})
        finally:
            queue.close()
    except Exception as error:
        log.exception("Mesajul de prelucrare nu a putut fi trimis.")
        with user_transaction(user) as connection:
            connection.execute(
                text("UPDATE document_versions SET status = 'failed' WHERE id = :id"),
                {"id": version_id},
            )
        raise HTTPException(
            503, "Prelucrarea nu a putut porni. Încearcă din nou."
        ) from error


def readable_document(
    connection: Connection,
    document_id: uuid.UUID,
    user: Row,
    roles: set[str],
    refusal: str,
) -> Row:
    """Întoarce documentul, dacă contul are în baza lui unul dintre roluri.

    Un cont care nu e membru primește același 404 ca pentru un document
    inexistent; unul cu alt rol primește 403 cu mesajul din refusal.
    """
    document = connection.execute(
        text("SELECT id, kb_id, title FROM documents WHERE id = :id"),
        {"id": document_id},
    ).fetchone()
    if document is None:
        raise HTTPException(404, DOCUMENT_NOT_FOUND)
    try:
        check_role(connection, document.kb_id, user, roles, refusal)
    except HTTPException as error:
        if error.status_code == 404:
            raise HTTPException(404, DOCUMENT_NOT_FOUND) from error
        raise
    return document


@router.get("/api/documents/{document_id}/file")
def download_document(document_id: uuid.UUID, user: Row = Depends(current_user)):
    """Trimite fișierul original al ultimei versiuni a documentului.

    Au voie toți membrii bazei și administratorii. Fișierul e citit din
    stocare de api, după verificare; browserul nu primește o adresă directă
    către stocare.
    """
    with user_transaction(user) as connection:
        document = readable_document(
            connection, document_id, user, {"owner", "editor", "reader"}, ""
        )
        blob_path = connection.execute(
            text(
                "SELECT blob_path FROM document_versions "
                "WHERE document_id = :id ORDER BY created_at DESC LIMIT 1"
            ),
            {"id": document_id},
        ).scalar()
    # Fișierul e adus întâi într-un fișier temporar din /tmp, apoi trimis
    # bucată cu bucată; BackgroundTask îl închide (și deci îl șterge) după
    # ce răspunsul a plecat.
    temporary = tempfile.TemporaryFile()  # noqa: SIM115 (închis de BackgroundTask)
    try:
        get_blob_store().load(blob_path, temporary)
    except Exception as error:
        temporary.close()
        log.exception("Fișierul nu a putut fi citit din stocare.")
        raise HTTPException(
            503, "Stocarea de fișiere nu răspunde. Încearcă din nou."
        ) from error
    temporary.seek(0)
    # Numele fișierului e titlul documentului. filename* îl dă cu diacritice,
    # codificat ca în RFC 5987 (quote înlocuiește orice semn neobișnuit, deci
    # ghilimelele și liniile noi nu pot strica antetul); filename e varianta
    # pentru programele vechi, fără nimic în afară de litere, cifre, - _ și .
    name = (
        document.title
        if document.title.lower().endswith(".pdf")
        else f"{document.title}.pdf"
    )
    plain = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    return StreamingResponse(
        iter(lambda: temporary.read(CHUNK_BYTES), b""),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{plain}"; '
            f"filename*=UTF-8''{quote(name)}"
        },
        background=BackgroundTask(temporary.close),
    )


# status_code=204: „No Content", cererea a reușit și nu are nimic de întors.
@router.delete("/api/documents/{document_id}", status_code=204)
def delete_document(document_id: uuid.UUID, user: Row = Depends(current_user)):
    """Șterge un document, cu toate versiunile, paginile și fragmentele lui.

    Au voie proprietarul bazei și administratorii. Rândurile dispar într-o
    singură tranzacție (ON DELETE CASCADE), apoi fișierele din stocare. Un
    worker care lucra la document găsește versiunea lipsă și renunță.
    """
    with user_transaction(user) as connection:
        readable_document(
            connection,
            document_id,
            user,
            {"owner"},
            "Doar proprietarul poate șterge documente.",
        )
        blob_paths = delete_rows(connection, document_id)
    delete_files(blob_paths)


def delete_rows(connection: Connection, document_id: uuid.UUID) -> list[str]:
    """Șterge documentul cu versiunile lui; întoarce căile fișierelor lor."""
    blob_paths = (
        connection.execute(
            text("SELECT blob_path FROM document_versions WHERE document_id = :id"),
            {"id": document_id},
        )
        .scalars()
        .all()
    )
    connection.execute(
        text("DELETE FROM documents WHERE id = :id"), {"id": document_id}
    )
    return blob_paths


def delete_files(blob_paths: list[str]) -> None:
    """Șterge din stocare fișierele date."""
    store = get_blob_store()
    for blob_path in blob_paths:
        # Documentul nu mai există pentru nimeni; un fișier rămas în stocare
        # e doar spațiu ocupat, deci eroarea e scrisă în jurnal, nu întoarsă.
        try:
            store.delete(blob_path)
        except Exception:
            log.exception("Fișierul %s nu a putut fi șters din stocare.", blob_path)


@router.post("/api/documents/{document_id}/approve")
def approve_document(document_id: uuid.UUID, user: Row = Depends(current_user)):
    """Scoate din carantină un document cu pagini suspecte și îl trimite la indexare.

    Au voie proprietarul bazei și administratorii. Textul e deja scos, deci
    workerul face doar indexarea.
    """
    with user_transaction(user) as connection:
        readable_document(
            connection,
            document_id,
            user,
            {"owner"},
            "Doar proprietarul poate aproba documente.",
        )
        # Condiția status = 'quarantined' face ca, la două cereri simultane,
        # doar prima să schimbe rândul.
        version_id = connection.execute(
            text(
                "UPDATE document_versions SET status = 'ocr_done' "
                "WHERE document_id = :id AND status = 'quarantined' RETURNING id"
            ),
            {"id": document_id},
        ).scalar_one_or_none()
        if version_id is None:
            raise HTTPException(409, NOT_QUARANTINED)
    send_to_worker(user, version_id)
    return {"version_id": str(version_id), "status": "ocr_done"}


@router.post("/api/documents/{document_id}/reject", status_code=204)
def reject_document(document_id: uuid.UUID, user: Row = Depends(current_user)):
    """Respinge un document din carantină: îl șterge, cu fișierul lui.

    Au voie proprietarul bazei și administratorii.
    """
    with user_transaction(user) as connection:
        readable_document(
            connection,
            document_id,
            user,
            {"owner"},
            "Doar proprietarul poate respinge documente.",
        )
        quarantined = connection.execute(
            text(
                "SELECT 1 FROM document_versions "
                "WHERE document_id = :id AND status = 'quarantined'"
            ),
            {"id": document_id},
        ).fetchone()
        if quarantined is None:
            raise HTTPException(409, NOT_QUARANTINED)
        blob_paths = delete_rows(connection, document_id)
    delete_files(blob_paths)
