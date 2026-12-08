"""Testele pentru tokenul de reîmprospătare: emitere, rotire, expirare, ieșire.

Au nevoie de o bază de date PostgreSQL cu migrările aplicate. Se rulează cu:
scripts/test-api.sh   (din rădăcina repo-ului)

Fiecare test își face clientul lui: clientul păstrează cookie-urile între
cereri, iar un client împărțit ar duce cookie-ul unui test în următorul.
"""

from sqlalchemy import text

from app.tokens import hash_refresh_token, read_access_token
from common.database import get_engine
from tests.helpers import (
    find_refresh_token,
    find_user,
    new_client,
    register_and_login,
)


def test_reimprospatarea_da_un_token_de_acces_al_aceluiasi_cont():
    client = new_client()
    register_and_login(client, "sesiune@test.invalid")
    refresh_token = client.cookies.get("refresh_token")
    # În bază stă amprenta tokenului, nu tokenul.
    assert find_refresh_token(refresh_token) is None
    assert find_refresh_token(hash_refresh_token(refresh_token)) is not None

    response = client.post("/api/auth/refresh")
    assert response.status_code == 200
    user = find_user("sesiune@test.invalid")
    assert read_access_token(response.json()["access_token"]) == str(user.id)


def test_un_token_folosit_nu_mai_poate_fi_folosit():
    client = new_client()
    register_and_login(client, "rotire@test.invalid")
    old_token = client.cookies.get("refresh_token")
    client.post("/api/auth/refresh")
    # Clientul a primit alt token în locul celui folosit.
    assert client.cookies.get("refresh_token") != old_token

    # Tokenul vechi, trimis de un alt client, e refuzat.
    response = new_client().post(
        "/api/auth/refresh", headers={"Cookie": f"refresh_token={old_token}"}
    )
    assert response.status_code == 401


def test_un_token_expirat_este_refuzat():
    client = new_client()
    register_and_login(client, "expirat@test.invalid")
    refresh_token = client.cookies.get("refresh_token")
    # Mută expirarea în trecut, direct în bază.
    with get_engine().begin() as connection:
        connection.execute(
            text(
                "UPDATE refresh_tokens SET expires_at = now() - interval '1 minute' "
                "WHERE token_hash = :token_hash"
            ),
            {"token_hash": hash_refresh_token(refresh_token)},
        )
    response = client.post("/api/auth/refresh")
    assert response.status_code == 401


def test_reimprospatarea_fara_cookie_este_refuzata():
    response = new_client().post("/api/auth/refresh")
    assert response.status_code == 401


def test_dupa_iesire_tokenul_nu_mai_poate_fi_folosit():
    client = new_client()
    register_and_login(client, "iesire@test.invalid")
    refresh_token = client.cookies.get("refresh_token")
    response = client.post("/api/auth/logout")
    assert response.status_code == 200
    assert find_refresh_token(hash_refresh_token(refresh_token)) is None

    response = new_client().post(
        "/api/auth/refresh", headers={"Cookie": f"refresh_token={refresh_token}"}
    )
    assert response.status_code == 401
