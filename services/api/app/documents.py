"""Rutele documentelor."""

import hashlib
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy import Row, text
from sqlalchemy.exc import IntegrityError

from app.auth import current_user
from app.knowledge_bases import check_role
from app.messages import open_queue
from app.storage import get_blob_store
from common.database import get_engine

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
    with get_engine().begin() as connection:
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
    with get_engine().begin() as connection:
        duplicate = connection.execute(
            text(
                "SELECT 1 FROM document_versions "
                "WHERE kb_id = :kb_id AND sha256 = :sha256"
            ),
            {"kb_id": kb_id, "sha256": sha256},
        ).fetchone()
        if duplicate is not None:
            raise HTTPException(409, DUPLICATE_REFUSAL)
        # Câți octeți ocupă fișierele încărcate până acum de cont. Fără
        # coalesce, suma peste niciun rând ar fi NULL, nu 0.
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
        with get_engine().begin() as connection:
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
        with get_engine().begin() as connection:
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


@router.get("/api/documents/{document_id}")
def read_document(document_id: uuid.UUID, user: Row = Depends(current_user)):
    """Întoarce un document și starea prelucrării fiecărei versiuni a lui.

    Au voie toți membrii bazei de cunoștințe din care face parte documentul,
    oricare le-ar fi rolul, și administratorii.
    """
    with get_engine().begin() as connection:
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
