"""Testele pentru rutele bazelor de cunoștințe.

Au nevoie de o bază de date PostgreSQL cu migrările aplicate. Se rulează cu:
scripts/test-api.sh   (din rădăcina repo-ului)
"""

from tests.helpers import (
    count_knowledge_bases,
    find_members,
    find_user,
    new_client,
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
