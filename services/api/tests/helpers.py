"""Ajutoare folosite de testele care lucrează cu rutele și cu baza de date."""

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import get_engine
from app.main import app


def new_client() -> TestClient:
    """Întoarce un client de test nou, legat direct de aplicație.

    Clientul ține minte cookie-urile primite, ca un browser. Adresa lui e
    https, fiindcă un cookie marcat Secure e trimis înapoi doar pe https.
    """
    return TestClient(app, base_url="https://testserver")


def register_and_login(client: TestClient, email: str):
    """Creează un cont cu adresa dată și îl autentifică; întoarce răspunsul de la login."""
    password = "parola-de-proba-1"
    client.post(
        "/api/auth/register",
        json={"email": email, "display_name": "Cont de test", "password": password},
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
