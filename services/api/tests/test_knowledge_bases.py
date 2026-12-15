"""Testele pentru rutele bazelor de cunoștințe.

Au nevoie de o bază de date PostgreSQL cu migrările aplicate. Se rulează cu:
scripts/test-api.sh   (din rădăcina repo-ului)
"""

from tests.helpers import (
    add_member,
    admin_headers,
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
        json={"email": guest["email"], "role": "editor"},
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
        json={"email": editor["email"], "role": "editor"},
        headers=owner["headers"],
    )
    response = client.post(
        f"/api/knowledge-bases/{kb_id}/members",
        json={"email": guest["email"], "role": "reader"},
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
        json={"email": stranger["email"], "role": "editor"},
        headers=stranger["headers"],
    )
    assert response.status_code == 404
    assert find_role(kb_id, stranger["id"]) is None


def test_rolul_proprietarului_nu_se_poate_schimba():
    owner = new_account("proprietar-4@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Baza 4")
    response = client.post(
        f"/api/knowledge-bases/{kb_id}/members",
        json={"email": owner["email"], "role": "reader"},
        headers=owner["headers"],
    )
    assert response.status_code == 400
    assert find_role(kb_id, owner["id"]) == "owner"


def test_administratorul_adauga_membri_fara_sa_fie_membru():
    owner = new_account("proprietar-5@test.invalid")
    guest = new_account("invitat-5@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Baza 5")
    response = client.post(
        f"/api/knowledge-bases/{kb_id}/members",
        json={"email": guest["email"], "role": "reader"},
        headers=admin_headers(),
    )
    assert response.status_code == 200
    assert find_role(kb_id, guest["id"]) == "reader"


def test_lista_are_doar_bazele_contului_cu_rolul_lui():
    owner = new_account("proprietar-6@test.invalid")
    reader = new_account("cititor-6@test.invalid")
    new_knowledge_base(client, owner, "Baza 6 a")
    shared = new_knowledge_base(client, owner, "Baza 6 b")
    add_member(client, owner, shared, reader, "reader")
    response = client.get("/api/knowledge-bases", headers=reader["headers"])
    assert response.status_code == 200
    assert response.json()["knowledge_bases"] == [
        {"id": shared, "name": "Baza 6 b", "role": "reader"}
    ]
    names = [
        kb["name"]
        for kb in client.get("/api/knowledge-bases", headers=owner["headers"]).json()[
            "knowledge_bases"
        ]
    ]
    assert names == ["Baza 6 a", "Baza 6 b"]


def test_administratorul_vede_si_bazele_in_care_nu_e_membru():
    owner = new_account("proprietar-7@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Baza 7")
    response = client.get("/api/knowledge-bases", headers=admin_headers())
    assert {"id": kb_id, "name": "Baza 7", "role": None} in response.json()[
        "knowledge_bases"
    ]


def test_proprietarul_vede_membrii_iar_editorul_nu():
    owner = new_account("membri-1@test.invalid")
    editor = new_account("membri-2@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Baza membri 1")
    add_member(client, owner, kb_id, editor, "editor")
    response = client.get(
        f"/api/knowledge-bases/{kb_id}/members", headers=owner["headers"]
    )
    assert response.status_code == 200
    members = response.json()["members"]
    assert [(m["email"], m["role"]) for m in members] == [
        ("membri-1@test.invalid", "owner"),
        ("membri-2@test.invalid", "editor"),
    ]
    response = client.get(
        f"/api/knowledge-bases/{kb_id}/members", headers=editor["headers"]
    )
    assert response.status_code == 403


def test_o_adresa_fara_cont_nu_e_adaugata():
    owner = new_account("membri-3@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Baza membri 2")
    response = client.post(
        f"/api/knowledge-bases/{kb_id}/members",
        json={"email": "nimeni@test.invalid", "role": "reader"},
        headers=owner["headers"],
    )
    assert response.status_code == 404


def test_proprietarul_scoate_un_membru_dar_nu_pe_sine():
    owner = new_account("membri-4@test.invalid")
    reader = new_account("membri-5@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Baza membri 3")
    add_member(client, owner, kb_id, reader, "reader")
    response = client.delete(
        f"/api/knowledge-bases/{kb_id}/members/{reader['id']}",
        headers=owner["headers"],
    )
    assert response.status_code == 204
    assert find_role(kb_id, reader["id"]) is None
    response = client.delete(
        f"/api/knowledge-bases/{kb_id}/members/{owner['id']}",
        headers=owner["headers"],
    )
    assert response.status_code == 400
    assert find_role(kb_id, owner["id"]) == "owner"
