"""Testele căutării (app/search.py).

Fragmentele sunt puse direct în bază, cu vectori aleși de mână, iar serviciul
embed e înlocuit cu o funcție care dă întrebării un vector fix; așa testul
știe dinainte ordinea corectă.

Au nevoie de o bază de date PostgreSQL cu migrările aplicate. Se rulează cu:
scripts/test-api.sh   (din rădăcina repo-ului)
"""

import uuid

from app import search
from tests.helpers import (
    add_chunk,
    new_account,
    new_client,
    new_knowledge_base,
    unit_vector,
)

client = new_client()


def test_fragmentul_gasit_in_toate_listele_iese_primul(monkeypatch):
    owner = new_account("cautare-ordine@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Căutare: ordinea")
    # Întrebarea are vectorul cu 1 pe poziția 0.
    monkeypatch.setattr(search, "embed", lambda texts: [unit_vector(0)])
    # Apropiat ca înțeles și ca titlu, și conține cuvântul căutat: e în toate
    # cele trei liste pe primul loc.
    best = add_chunk(
        kb_id, owner["id"], "Se dă bisoprolol.", unit_vector(0), unit_vector(0)
    )
    # Conține cuvântul, dar e departe ca înțeles.
    add_chunk(
        kb_id,
        owner["id"],
        "Doza de bisoprolol crește treptat.",
        unit_vector(1),
        unit_vector(1),
    )
    # Apropiat ca înțeles, fără cuvântul căutat.
    add_chunk(
        kb_id, owner["id"], "Se măsoară tensiunea.", unit_vector(0), unit_vector(2)
    )

    response = client.post(
        "/api/search",
        json={"question": "bisoprolol", "kb_ids": [kb_id]},
        headers=owner["headers"],
    )

    assert response.status_code == 200
    results = response.json()["results"]
    assert len(results) == 3
    assert results[0]["chunk_id"] == best
    # Scorurile scad de la primul la ultimul.
    scores = [result["score"] for result in results]
    assert scores == sorted(scores, reverse=True)


def test_alte_baze_si_versiunile_neindexate_nu_apar(monkeypatch):
    owner = new_account("cautare-filtru@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Căutare: a mea")
    other_kb_id = new_knowledge_base(client, owner, "Căutare: alta")
    monkeypatch.setattr(search, "embed", lambda texts: [unit_vector(0)])
    mine = add_chunk(kb_id, owner["id"], "Text bun.", unit_vector(0), unit_vector(0))
    # Aceeași potrivire, dar în altă bază sau într-o versiune încă neindexată.
    add_chunk(other_kb_id, owner["id"], "Text bun.", unit_vector(0), unit_vector(0))
    add_chunk(
        kb_id,
        owner["id"],
        "Text bun.",
        unit_vector(0),
        unit_vector(0),
        status="indexing",
    )

    response = client.post(
        "/api/search",
        json={"question": "text", "kb_ids": [kb_id]},
        headers=owner["headers"],
    )

    assert [result["chunk_id"] for result in response.json()["results"]] == [mine]


def test_cine_nu_e_membru_primeste_404(monkeypatch):
    owner = new_account("cautare-proprietar@test.invalid")
    stranger = new_account("cautare-strain@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Căutare: privată")
    monkeypatch.setattr(search, "embed", lambda texts: [unit_vector(0)])

    response = client.post(
        "/api/search",
        json={"question": "orice", "kb_ids": [kb_id]},
        headers=stranger["headers"],
    )

    assert response.status_code == 404


def test_embed_oprit_da_503(monkeypatch):
    owner = new_account("cautare-embed@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Căutare: embed oprit")

    def embed_stopped(texts):
        raise ConnectionRefusedError("embed nu răspunde")

    monkeypatch.setattr(search, "embed", embed_stopped)

    response = client.post(
        "/api/search",
        json={"question": "orice", "kb_ids": [kb_id]},
        headers=owner["headers"],
    )

    assert response.status_code == 503


def test_cuvintele_de_legatura_sunt_scoase_si_restul_legate_cu_sau():
    question = "Care este doza de bisoprolol pentru pacienții cu insuficiență cardiacă?"

    assert search.keyword_terms(question) == (
        "doza | bisoprolol | pacienții | insuficiență | cardiacă"
    )


def test_ajunge_ca_fragmentul_sa_contina_doar_unele_cuvinte(monkeypatch):
    owner = new_account("cautare-sau@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Căutare: unele cuvinte")
    monkeypatch.setattr(search, "embed", lambda texts: [unit_vector(0)])
    # Fragmentul are doar „bisoprolol" din întrebare.
    found = add_chunk(
        kb_id, owner["id"], "Se dă bisoprolol.", unit_vector(1), unit_vector(1)
    )

    response = client.post(
        "/api/search",
        json={"question": "doza de bisoprolol la vârstnici", "kb_ids": [kb_id]},
        headers=owner["headers"],
    )

    assert [result["chunk_id"] for result in response.json()["results"]] == [found]


def test_membrul_citeste_fragmentul_iar_strainul_primeste_404():
    owner = new_account("fragment-proprietar@test.invalid")
    stranger = new_account("fragment-strain@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Fragment: privat")
    chunk_id = add_chunk(
        kb_id, owner["id"], "Textul fragmentului.", unit_vector(0), unit_vector(0)
    )

    response = client.get(f"/api/chunks/{chunk_id}", headers=owner["headers"])
    assert response.status_code == 200
    assert response.json()["text"] == "Textul fragmentului."
    assert response.json()["document_title"] == "Ghid de test"

    stranger_response = client.get(
        f"/api/chunks/{chunk_id}", headers=stranger["headers"]
    )
    missing = client.get(f"/api/chunks/{uuid.uuid4()}", headers=stranger["headers"])
    assert stranger_response.status_code == missing.status_code == 404
    assert stranger_response.json() == missing.json()


def test_fragmentul_unei_versiuni_neindexate_nu_se_citeste():
    owner = new_account("fragment-carantina@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Fragment: carantină")
    chunk_id = add_chunk(
        kb_id,
        owner["id"],
        "Text suspect.",
        unit_vector(0),
        unit_vector(0),
        status="quarantined",
    )
    response = client.get(f"/api/chunks/{chunk_id}", headers=owner["headers"])
    assert response.status_code == 404
