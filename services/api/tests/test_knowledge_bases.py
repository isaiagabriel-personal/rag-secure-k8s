"""Testele pentru rutele bazelor de cunoștințe.

Au nevoie de o bază de date PostgreSQL cu migrările aplicate. Se rulează cu:
scripts/test-api.sh   (din rădăcina repo-ului)
"""

from app.create_admin import create_admin
from tests.helpers import (
    count_knowledge_bases,
    find_members,
    find_role,
    find_user,
    new_account,
    new_client,
    new_knowledge_base,
    register_and_login,
)

client = new_client()


def test_cine_creeaza_baza_devine_owner():
    login = register_and_login(client, "proprietar@test.invalid")
    token = login.json()["access_token"]
    response = client.post(
        "/api/knowledge-bases",
        json={"name": "Cardiologie"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201
    members = find_members(response.json()["id"])
    # Un singur membru: contul din token, cu rolul owner.
    assert len(members) == 1
    assert members[0].user_id == find_user("proprietar@test.invalid").id
    assert members[0].role == "owner"


def test_fara_token_nu_se_creeaza_nicio_baza():
    response = client.post("/api/knowledge-bases", json={"name": "Fara token"})
    assert response.status_code == 401
    assert count_knowledge_bases("Fara token") == 0


def test_proprietarul_adauga_un_membru():
    owner = new_account("proprietar-1@test.invalid")
    guest = new_account("invitat-1@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Baza 1")
    response = client.post(
        f"/api/knowledge-bases/{kb_id}/members",
        json={"user_id": guest["id"], "role": "editor"},
        headers=owner["headers"],
    )
    assert response.status_code == 200
    assert find_role(kb_id, guest["id"]) == "editor"


def test_un_editor_nu_poate_adauga_membri():
    owner = new_account("proprietar-2@test.invalid")
    editor = new_account("editor-2@test.invalid")
    guest = new_account("invitat-2@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Baza 2")
    client.post(
        f"/api/knowledge-bases/{kb_id}/members",
        json={"user_id": editor["id"], "role": "editor"},
        headers=owner["headers"],
    )
    response = client.post(
        f"/api/knowledge-bases/{kb_id}/members",
        json={"user_id": guest["id"], "role": "reader"},
        headers=editor["headers"],
    )
    assert response.status_code == 403
    assert find_role(kb_id, guest["id"]) is None


def test_cine_nu_e_membru_nu_afla_ca_baza_exista():
    owner = new_account("proprietar-3@test.invalid")
    stranger = new_account("strain-3@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Baza 3")
    # Străinul încearcă să se adauge singur.
    response = client.post(
        f"/api/knowledge-bases/{kb_id}/members",
        json={"user_id": stranger["id"], "role": "editor"},
        headers=stranger["headers"],
    )
    assert response.status_code == 404
    assert find_role(kb_id, stranger["id"]) is None


def test_rolul_proprietarului_nu_se_poate_schimba():
    owner = new_account("proprietar-4@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Baza 4")
    response = client.post(
        f"/api/knowledge-bases/{kb_id}/members",
        json={"user_id": owner["id"], "role": "reader"},
        headers=owner["headers"],
    )
    assert response.status_code == 400
    assert find_role(kb_id, owner["id"]) == "owner"


def test_administratorul_adauga_membri_fara_sa_fie_membru():
    owner = new_account("proprietar-5@test.invalid")
    guest = new_account("invitat-5@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Baza 5")
    create_admin("admin-5@test.invalid", "Administrator", "parola-de-admin-1")
    login = client.post(
        "/api/auth/login",
        json={"email": "admin-5@test.invalid", "password": "parola-de-admin-1"},
    )
    response = client.post(
        f"/api/knowledge-bases/{kb_id}/members",
        json={"user_id": guest["id"], "role": "reader"},
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
    )
    assert response.status_code == 200
    assert find_role(kb_id, guest["id"]) == "reader"
