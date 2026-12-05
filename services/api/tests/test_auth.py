"""Testele pentru rutele de autentificare.

Au nevoie de o bază de date PostgreSQL cu migrările aplicate. Se rulează cu:
scripts/test-api.sh   (din rădăcina repo-ului)
"""

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import get_engine
from app.main import app
from app.passwords import password_matches

# Client de test legat direct de aplicație.
client = TestClient(app)


def find_user(email: str):
    """Întoarce rândul din users cu adresa dată, sau None dacă nu există."""
    with get_engine().begin() as connection:
        return connection.execute(
            text(
                "SELECT email, display_name, password_hash FROM users "
                "WHERE email = :email"
            ),
            {"email": email},
        ).fetchone()


def test_inregistrarea_creeaza_contul():
    response = client.post(
        "/api/auth/register",
        json={
            "email": "nou@test.invalid",
            "display_name": "Cont Nou",
            "password": "parola-de-proba-1",
        },
    )
    assert response.status_code == 200
    user = find_user("nou@test.invalid")
    assert user.display_name == "Cont Nou"
    # În bază ajunge amprenta parolei, nu parola.
    assert user.password_hash != "parola-de-proba-1"
    assert password_matches("parola-de-proba-1", user.password_hash) is True


def test_adresa_este_pastrata_cu_litere_mici():
    client.post(
        "/api/auth/register",
        json={
            "email": "Ana.Pop@Test.Invalid",
            "display_name": "Ana Pop",
            "password": "parola-de-proba-1",
        },
    )
    assert find_user("ana.pop@test.invalid") is not None


def test_a_doua_inregistrare_nu_schimba_contul():
    # O a doua înregistrare pe aceeași adresă nu poate prelua contul: numele
    # și parola rămân cele de la prima.
    client.post(
        "/api/auth/register",
        json={
            "email": "dublat@test.invalid",
            "display_name": "Primul",
            "password": "parola-initiala-1",
        },
    )
    client.post(
        "/api/auth/register",
        json={
            "email": "dublat@test.invalid",
            "display_name": "Al doilea",
            "password": "alta-parola-22",
        },
    )
    user = find_user("dublat@test.invalid")
    assert user.display_name == "Primul"
    assert password_matches("parola-initiala-1", user.password_hash) is True
    assert password_matches("alta-parola-22", user.password_hash) is False


def test_raspunsul_nu_spune_daca_adresa_avea_cont():
    # Prima cerere creează contul, a doua găsește adresa folosită; cele două
    # răspunsuri sunt identice.
    body = {
        "email": "acelasi@test.invalid",
        "display_name": "Acelasi",
        "password": "parola-de-proba-1",
    }
    first = client.post("/api/auth/register", json=body)
    second = client.post("/api/auth/register", json=body)
    assert first.status_code == second.status_code
    assert first.json() == second.json()
