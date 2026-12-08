"""Ajutoare folosite de testele care lucrează cu baza de date.

Workerul se conectează ca app_worker, care are voie doar să schimbe versiuni,
pagini și joburi. Rândurile de care are nevoie un test (cont, bază de
cunoștințe, document, versiune, job) sunt create aici cu utilizatorul
administrator, la fel cum în cluster le creează api.
"""

import io
import os
import secrets
import uuid

from sqlalchemy import URL, Engine, create_engine, text

from app import main
from app.jobs import find_blob_path
from common.memory_blob_store import MemoryBlobStore
from common.memory_queue import MemoryQueue

# Motorul de conexiuni al administratorului. Gol până la prima folosire.
saved_admin_engine = None


def admin_engine() -> Engine:
    """Întoarce motorul de conexiuni al administratorului bazei de test.

    Adresa bazei e cea folosită și de codul testat. Diferă utilizatorul
    (postgres) și parola, pusă de scripts/test-worker.sh în TEST_ADMIN_PASSWORD.
    """
    global saved_admin_engine
    if saved_admin_engine is None:
        url = URL.create(
            drivername="postgresql+psycopg",
            host=os.environ["DB_HOST"],
            port=int(os.environ["DB_PORT"]),
            database=os.environ["DB_NAME"],
            username="postgres",
            password=os.environ["TEST_ADMIN_PASSWORD"],
        )
        saved_admin_engine = create_engine(url)
    return saved_admin_engine


def new_version() -> uuid.UUID:
    """Creează o versiune de document încărcată și jobul ei; întoarce id-ul versiunii.

    Versiunea e în starea „uploaded", iar jobul în „queued", cu zero
    încercări: starea în care le lasă api după o încărcare.
    """
    # token_hex(n) întoarce n octeți aleatori scriși în baza 16, adică 2n
    # caractere. Adresa de e-mail și amprenta fișierului trebuie să fie unice
    # în bază, deci fiecare chemare primește altele.
    email = f"test-{secrets.token_hex(8)}@test.invalid"
    sha256 = secrets.token_hex(32)
    with admin_engine().begin() as connection:
        # RETURNING id întoarce id-ul generat de bază pentru rândul nou, iar
        # scalar_one() scoate acea singură valoare din rezultat.
        user_id = connection.execute(
            text(
                "INSERT INTO users (email, display_name, password_hash) "
                "VALUES (:email, 'Cont de test', 'fara-parola') RETURNING id"
            ),
            {"email": email},
        ).scalar_one()
        kb_id = connection.execute(
            text(
                "INSERT INTO knowledge_bases (name, owner_id) "
                "VALUES ('Baza de test', :owner_id) RETURNING id"
            ),
            {"owner_id": user_id},
        ).scalar_one()
        document_id = connection.execute(
            text(
                "INSERT INTO documents (kb_id, title) "
                "VALUES (:kb_id, 'Document de test') RETURNING id"
            ),
            {"kb_id": kb_id},
        ).scalar_one()
        version_id = connection.execute(
            text(
                "INSERT INTO document_versions "
                "(document_id, kb_id, blob_path, sha256, size_bytes, uploaded_by) "
                "VALUES (:document_id, :kb_id, :blob_path, :sha256, 1000, :uploaded_by) "
                "RETURNING id"
            ),
            {
                "document_id": document_id,
                "kb_id": kb_id,
                "blob_path": f"test/{sha256}.pdf",
                "sha256": sha256,
                "uploaded_by": user_id,
            },
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO jobs (type, version_id, kb_id) "
                "VALUES ('ocr', :version_id, :kb_id)"
            ),
            {"version_id": version_id, "kb_id": kb_id},
        )
    return version_id


def read_state(version_id: uuid.UUID):
    """Întoarce starea versiunii și a jobului ei de extragere a textului.

    Rândul întors are câmpurile version_status, pages_count, job_status,
    attempts și last_error.
    """
    with admin_engine().begin() as connection:
        return connection.execute(
            text(
                "SELECT document_versions.status AS version_status, "
                "document_versions.pages_count, "
                "jobs.status AS job_status, jobs.attempts, jobs.last_error "
                "FROM document_versions "
                "JOIN jobs ON jobs.version_id = document_versions.id "
                "WHERE document_versions.id = :id AND jobs.type = 'ocr'"
            ),
            {"id": version_id},
        ).one()


def read_pages_text(version_id: uuid.UUID) -> list[str]:
    """Întoarce textele paginilor scrise pentru versiune, în ordinea paginilor."""
    with admin_engine().begin() as connection:
        # scalars() scoate din fiecare rând singura lui coloană; all() le
        # adună într-o listă.
        return (
            connection.execute(
                text("SELECT text FROM pages WHERE version_id = :id ORDER BY page_no"),
                {"id": version_id},
            )
            .scalars()
            .all()
        )


def publish_version(monkeypatch, version_id: uuid.UUID, content: bytes) -> MemoryQueue:
    """Pregătește prelucrarea unei versiuni: fișierul ei în stocare și mesajul în coadă.

    Întoarce coada, în care așteaptă mesajul versiunii. content e conținutul
    fișierului pe care îl va descărca workerul.
    """
    # MemoryBlobStore: stocare ținută în memorie, cu aceleași metode ca cea
    # reală. Fișierul e pus la calea scrisă în rândul versiunii.
    # io.BytesIO: octeți din memorie care se poartă ca un fișier deschis.
    store = MemoryBlobStore()
    store.save(find_blob_path(version_id), io.BytesIO(content))
    # monkeypatch, primit de test de la pytest, înlocuiește o funcție pe durata
    # testului: main.get_blob_store() întoarce stocarea din memorie.
    monkeypatch.setattr(main, "get_blob_store", lambda: store)
    # MemoryQueue: coadă ținută în memorie, cu aceleași metode ca cea reală.
    # Mesajul poartă id-ul ca text, la fel cum îl trimite api.
    queue = MemoryQueue()
    queue.publish("ingest", {"version_id": str(version_id)})
    return queue
