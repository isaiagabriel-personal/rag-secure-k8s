"""Ajutoare folosite de testele care lucrează cu rutele și cu baza de date."""

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.create_admin import create_admin
from app.db import get_engine
from app.main import app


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
