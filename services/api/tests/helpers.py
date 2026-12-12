"""Ajutoare folosite de testele care lucrează cu rutele și cu baza de date."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.create_admin import create_admin
from app.main import app
from common.database import get_engine


def new_client() -> TestClient:
    """Întoarce un client de test nou, legat direct de aplicație.

    Clientul ține minte cookie-urile primite, ca un browser. Adresa lui e
    https, fiindcă un cookie marcat Secure e trimis înapoi doar pe https.
    """
    return TestClient(app, base_url="https://testserver")


# Antetul administratorului de test. E gol până la prima cerere, apoi e
# refolosit de toate testele din aceeași rulare.
saved_admin_headers: dict = {}


def admin_headers() -> dict:
    """Întoarce antetul Authorization al unui cont de administrator.

    Contul e creat și autentificat o singură dată pe rulare.
    """
    if not saved_admin_headers:
        password = "parola-de-admin-1"
        create_admin("admin@test.invalid", "Administrator", password)
        login = new_client().post(
            "/api/auth/login",
            json={"email": "admin@test.invalid", "password": password},
        )
        token = login.json()["access_token"]
        saved_admin_headers["Authorization"] = f"Bearer {token}"
    return saved_admin_headers


def register_and_login(client: TestClient, email: str):
    """Creează un cont cu adresa dată și îl autentifică; întoarce răspunsul de la login.

    Contul e creat în numele administratorului de test.
    """
    password = "parola-de-proba-1"
    client.post(
        "/api/auth/register",
        json={"email": email, "display_name": "Cont de test", "password": password},
        headers=admin_headers(),
    )
    return client.post("/api/auth/login", json={"email": email, "password": password})


def find_user(email: str):
    """Întoarce rândul din users cu adresa dată, sau None dacă nu există."""
    with get_engine().begin() as connection:
        return connection.execute(
            text(
                "SELECT id, email, display_name, password_hash FROM users "
                "WHERE email = :email"
            ),
            {"email": email},
        ).fetchone()


def find_refresh_token(token_hash: str):
    """Întoarce rândul din refresh_tokens cu amprenta dată, sau None dacă nu există."""
    with get_engine().begin() as connection:
        return connection.execute(
            text("SELECT user_id FROM refresh_tokens WHERE token_hash = :token_hash"),
            {"token_hash": token_hash},
        ).fetchone()


def find_members(kb_id: str):
    """Întoarce rândurile din kb_members ale bazei de cunoștințe date."""
    with get_engine().begin() as connection:
        return connection.execute(
            text("SELECT user_id, role FROM kb_members WHERE kb_id = :kb_id"),
            {"kb_id": kb_id},
        ).fetchall()


def count_knowledge_bases(name: str) -> int:
    """Întoarce câte baze de cunoștințe au numele dat."""
    with get_engine().begin() as connection:
        return connection.execute(
            text("SELECT count(*) FROM knowledge_bases WHERE name = :name"),
            {"name": name},
        ).scalar()


def new_account(email: str) -> dict:
    """Creează un cont și îl autentifică.

    Întoarce id-ul contului și antetul Authorization cu tokenul lui de acces.
    """
    login = register_and_login(new_client(), email)
    return {
        "id": str(find_user(email).id),
        "headers": {"Authorization": f"Bearer {login.json()['access_token']}"},
    }


def new_knowledge_base(client: TestClient, owner: dict, name: str) -> str:
    """Creează o bază de cunoștințe în numele contului dat; întoarce id-ul ei."""
    response = client.post(
        "/api/knowledge-bases", json={"name": name}, headers=owner["headers"]
    )
    return response.json()["id"]


def find_role(kb_id: str, user_id: str):
    """Întoarce rolul contului în baza de cunoștințe, sau None dacă nu e membru."""
    with get_engine().begin() as connection:
        return connection.execute(
            text(
                "SELECT role FROM kb_members "
                "WHERE kb_id = :kb_id AND user_id = :user_id"
            ),
            {"kb_id": kb_id, "user_id": user_id},
        ).scalar()


def add_member(client: TestClient, owner: dict, kb_id: str, account: dict, role: str):
    """Adaugă contul dat în baza de cunoștințe, cu rolul dat, în numele proprietarului."""
    client.post(
        f"/api/knowledge-bases/{kb_id}/members",
        json={"user_id": account["id"], "role": role},
        headers=owner["headers"],
    )


def find_versions(kb_id: str):
    """Întoarce rândurile din document_versions ale bazei de cunoștințe date."""
    with get_engine().begin() as connection:
        return connection.execute(
            text(
                "SELECT id, document_id, blob_path, sha256, size_bytes, status, "
                "uploaded_by FROM document_versions WHERE kb_id = :kb_id"
            ),
            {"kb_id": kb_id},
        ).fetchall()


def count_documents(kb_id: str) -> int:
    """Întoarce câte documente are baza de cunoștințe dată."""
    with get_engine().begin() as connection:
        return connection.execute(
            text("SELECT count(*) FROM documents WHERE kb_id = :kb_id"),
            {"kb_id": kb_id},
        ).scalar()


def find_jobs(version_id: str) -> list:
    """Întoarce joburile versiunii date, ca perechi (tip, stare), ordonate după tip."""
    with get_engine().begin() as connection:
        return connection.execute(
            text(
                "SELECT type, status FROM jobs WHERE version_id = :version_id "
                "ORDER BY type"
            ),
            {"version_id": version_id},
        ).all()


def set_storage_limit(user_id: str, limit_bytes: int) -> None:
    """Schimbă limita de spațiu a contului dat."""
    with get_engine().begin() as connection:
        connection.execute(
            text("UPDATE users SET storage_limit_bytes = :limit WHERE id = :id"),
            {"limit": limit_bytes, "id": user_id},
        )


def fail_indexing(version_id: str) -> None:
    """Aduce versiunea în starea lăsată de o indexare eșuată.

    Textul e scos (jobul ocr e încheiat), iar jobul index și-a epuizat
    încercările.
    """
    with get_engine().begin() as connection:
        connection.execute(
            text(
                "UPDATE jobs SET status = 'done' "
                "WHERE version_id = :id AND type = 'ocr'"
            ),
            {"id": version_id},
        )
        connection.execute(
            text(
                "UPDATE jobs SET status = 'failed', attempts = 4, "
                "last_error = 'eroare de probă', finished_at = now() "
                "WHERE version_id = :id AND type = 'index'"
            ),
            {"id": version_id},
        )
        connection.execute(
            text("UPDATE document_versions SET status = 'failed' WHERE id = :id"),
            {"id": version_id},
        )


def find_job(version_id: str, job_type: str):
    """Întoarce starea, încercările și eroarea jobului de tipul dat al versiunii."""
    with get_engine().begin() as connection:
        return connection.execute(
            text(
                "SELECT status, attempts, last_error FROM jobs "
                "WHERE version_id = :id AND type = :type"
            ),
            {"id": version_id, "type": job_type},
        ).fetchone()


def unit_vector(position: int) -> list[float]:
    """Întoarce un vector de 1024 de numere, cu 1 pe poziția dată și 0 în rest.

    Doi vectori cu 1 pe aceeași poziție sunt identici ca înțeles (distanța
    cosinus 0); cu 1 pe poziții diferite sunt cât se poate de departe.
    """
    vector = [0.0] * 1024
    vector[position] = 1.0
    return vector


def add_chunk(
    kb_id: str,
    uploaded_by: str,
    chunk_text: str,
    vector: list[float],
    title_vector: list[float],
    status: str = "ready",
) -> str:
    """Pune în baza de cunoștințe un document cu o versiune și un singur fragment.

    Fragmentul are textul și vectorii dați, ca testul să știe dinainte ce
    găsește căutarea. Întoarce id-ul fragmentului.
    """
    with get_engine().begin() as connection:
        document_id = connection.execute(
            text(
                "INSERT INTO documents (kb_id, title) VALUES (:kb_id, 'Ghid de test') RETURNING id"
            ),
            {"kb_id": kb_id},
        ).scalar()
        version_id = connection.execute(
            text(
                "INSERT INTO document_versions "
                "(document_id, kb_id, blob_path, sha256, size_bytes, status, uploaded_by) "
                "VALUES (:document_id, :kb_id, 'test', :sha256, 1, :status, :uploaded_by) "
                "RETURNING id"
            ),
            {
                "document_id": document_id,
                "kb_id": kb_id,
                # O amprentă oarecare, de 64 de caractere hexazecimale.
                "sha256": uuid.uuid4().hex * 2,
                "status": status,
                "uploaded_by": uploaded_by,
            },
        ).scalar()
        return str(
            connection.execute(
                text(
                    "INSERT INTO chunks (version_id, kb_id, page_no, chunk_no, title, "
                    "text, embedding, title_embedding) "
                    "VALUES (:version_id, :kb_id, 1, 0, 'Ghid de test', :text, "
                    "CAST(:vector AS vector), CAST(:title_vector AS vector)) RETURNING id"
                ),
                {
                    "version_id": version_id,
                    "kb_id": kb_id,
                    "text": chunk_text,
                    "vector": str(vector),
                    "title_vector": str(title_vector),
                },
            ).scalar()
        )
