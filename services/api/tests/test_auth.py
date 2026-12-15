"""Testele pentru rutele de autentificare.

Au nevoie de o bază de date PostgreSQL cu migrările aplicate. Se rulează cu:
scripts/test-api.sh   (din rădăcina repo-ului)
"""

import uuid

from app.passwords import password_matches
from app.tokens import create_access_token, read_access_token
from tests.helpers import admin_headers, find_user, new_client, register_and_login

client = new_client()


def test_inregistrarea_creeaza_contul():
    response = client.post(
        "/api/auth/register",
        json={
            "email": "nou@test.invalid",
            "display_name": "Cont Nou",
            "password": "parola-de-proba-1",
        },
        headers=admin_headers(),
    )
    assert response.status_code == 201
    user = find_user("nou@test.invalid")
    # Răspunsul poartă id-ul contului creat.
    assert response.json()["id"] == str(user.id)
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
        headers=admin_headers(),
    )
    assert find_user("ana.pop@test.invalid") is not None


def test_fara_token_nu_se_creeaza_niciun_cont():
    response = client.post(
        "/api/auth/register",
        json={
            "email": "strain@test.invalid",
            "display_name": "Strain",
            "password": "parola-de-proba-1",
        },
    )
    assert response.status_code == 401
    assert find_user("strain@test.invalid") is None


def test_un_cont_obisnuit_nu_poate_crea_conturi():
    login = register_and_login(new_client(), "obisnuit@test.invalid")
    response = client.post(
        "/api/auth/register",
        json={
            "email": "al-doilea@test.invalid",
            "display_name": "Al Doilea",
            "password": "parola-de-proba-1",
        },
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
    )
    assert response.status_code == 403
    assert find_user("al-doilea@test.invalid") is None


def test_o_adresa_cu_cont_este_refuzata_si_contul_ramane_neschimbat():
    client.post(
        "/api/auth/register",
        json={
            "email": "dublat@test.invalid",
            "display_name": "Primul",
            "password": "parola-initiala-1",
        },
        headers=admin_headers(),
    )
    response = client.post(
        "/api/auth/register",
        json={
            "email": "dublat@test.invalid",
            "display_name": "Al doilea",
            "password": "alta-parola-22",
        },
        headers=admin_headers(),
    )
    assert response.status_code == 409
    # Numele și parola rămân cele de la prima creare.
    user = find_user("dublat@test.invalid")
    assert user.display_name == "Primul"
    assert password_matches("parola-initiala-1", user.password_hash) is True
    assert password_matches("alta-parola-22", user.password_hash) is False


def test_raspunsul_de_refuz_nu_contine_parola_trimisa():
    # Parola e prea scurtă, deci cererea e respinsă la validare.
    response = client.post(
        "/api/auth/register",
        json={
            "email": "scurt@test.invalid",
            "display_name": "Parola Scurta",
            "password": "pisica7",
        },
        headers=admin_headers(),
    )
    assert response.status_code == 422
    # Răspunsul spune la ce câmp e greșeala, fără valoarea respinsă.
    assert response.json()["detail"][0]["loc"] == ["body", "password"]
    assert "pisica7" not in response.text


def test_login_cu_parola_buna_intoarce_token():
    client.post(
        "/api/auth/register",
        json={
            "email": "login@test.invalid",
            "display_name": "Login",
            "password": "parola-de-proba-1",
        },
        headers=admin_headers(),
    )
    response = client.post(
        "/api/auth/login",
        json={"email": "Login@Test.Invalid", "password": "parola-de-proba-1"},
    )
    assert response.status_code == 200
    # Tokenul primit poartă identificatorul contului din bază.
    user = find_user("login@test.invalid")
    assert read_access_token(response.json()["access_token"]) == str(user.id)


def test_login_cu_parola_gresita_este_refuzat():
    client.post(
        "/api/auth/register",
        json={
            "email": "gresit@test.invalid",
            "display_name": "Gresit",
            "password": "parola-de-proba-1",
        },
        headers=admin_headers(),
    )
    response = client.post(
        "/api/auth/login",
        json={"email": "gresit@test.invalid", "password": "alta-parola-22"},
    )
    assert response.status_code == 401
    assert "access_token" not in response.json()


def test_login_cu_adresa_fara_cont_este_refuzat():
    response = client.post(
        "/api/auth/login",
        json={"email": "lipsa@test.invalid", "password": "alta-parola-22"},
    )
    assert response.status_code == 401


def test_me_intoarce_contul_din_token():
    client.post(
        "/api/auth/register",
        json={
            "email": "eu@test.invalid",
            "display_name": "Eu",
            "password": "parola-de-proba-1",
        },
        headers=admin_headers(),
    )
    login = client.post(
        "/api/auth/login",
        json={"email": "eu@test.invalid", "password": "parola-de-proba-1"},
    )
    token = login.json()["access_token"]
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json() == {
        "id": str(find_user("eu@test.invalid").id),
        "email": "eu@test.invalid",
        "display_name": "Eu",
        "is_admin": False,
    }


def test_me_fara_token_este_refuzat():
    response = client.get("/api/auth/me")
    assert response.status_code == 401


def test_me_cu_tokenul_unui_cont_inexistent_este_refuzat():
    # Token semnat corect, pentru un identificator care nu e în tabela users.
    token = create_access_token(str(uuid.uuid4()))
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_schimbarea_parolei_cere_parola_veche_si_anuleaza_sesiunile():
    own_client = new_client()
    login = register_and_login(own_client, "parola-noua@test.invalid")
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    # Parola veche (cea din register_and_login), una greșită și cea nouă.
    old, wrong, new = "parola-de-proba-1", "gresita-1234", "parola-noua-12345"
    response = own_client.post(
        "/api/auth/password",
        json={"current_password": wrong, "new_password": new},
        headers=headers,
    )
    assert response.status_code == 403
    response = own_client.post(
        "/api/auth/password",
        json={"current_password": old, "new_password": new},
        headers=headers,
    )
    assert response.status_code == 204
    assert password_matches(new, find_user("parola-noua@test.invalid").password_hash)
    # Tokenul de reîmprospătare de dinainte nu mai deschide o sesiune.
    assert own_client.post("/api/auth/refresh").status_code == 401
