"""Testele rutelor conversațiilor (app/conversations.py).

Modelul e înlocuit cu ScriptedModel, care dă răspunsurile alese de test, iar
serviciul embed cu o funcție care dă întrebării un vector fix.

Au nevoie de o bază de date PostgreSQL cu migrările aplicate. Se rulează cu:
scripts/test-api.sh   (din rădăcina repo-ului)
"""

from app import ask, search
from tests.helpers import (
    ScriptedModel,
    add_chunk,
    ask_question,
    new_account,
    new_client,
    new_knowledge_base,
    read_events,
    reply_text,
    tool_call,
    unit_vector,
)

client = new_client()


def prepare(monkeypatch, model: ScriptedModel) -> None:
    """Pune modelul fals și un embed care dă mereu același vector."""
    monkeypatch.setenv("LLM_MODEL", "model-de-test")
    monkeypatch.setattr(ask, "chat", model)
    monkeypatch.setattr(search, "embed", lambda texts: [unit_vector(0)])


def test_raspunsul_vine_pe_evenimente_si_schimbul_e_salvat(monkeypatch):
    owner = new_account("intrebare-raspuns@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Întrebări: răspuns")
    chunk_id = add_chunk(
        kb_id,
        owner["id"],
        "Burghiul se schimbă cu cheia.",
        unit_vector(0),
        unit_vector(0),
    )
    prepare(
        monkeypatch,
        ScriptedModel(tool_call("schimbare burghiu"), reply_text("Cu cheia [1].")),
    )

    response = ask_question(client, owner, "Cum schimb burghiul?", kb_id)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = read_events(response)
    assert events[:4] == [
        ("status", {"text": "caut în documente"}),
        ("status", {"text": "fragmente găsite: 1"}),
        ("status", {"text": "scriu răspunsul"}),
        ("text", {"text": "Cu cheia [1]."}),
    ]
    kind, done = events[4]
    assert kind == "done"
    assert [source["chunk_id"] for source in done["sources"]] == [chunk_id]
    conversation = client.get(
        f"/api/conversations/{done['conversation_id']}", headers=owner["headers"]
    ).json()
    assert conversation["title"] == "Cum schimb burghiul?"
    [message] = conversation["messages"]
    assert message["id"] == done["message_id"]
    assert message["answer"] == "Cu cheia [1]."
    assert message["sources"] == done["sources"]
    assert message["kb_ids"] == [kb_id]


def test_a_doua_intrebare_primeste_istoricul(monkeypatch):
    owner = new_account("intrebare-istoric@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Întrebări: istoric")
    model = ScriptedModel(reply_text("Bună!"), reply_text("Cu plăcere!"))
    prepare(monkeypatch, model)

    first = read_events(ask_question(client, owner, "Salut", kb_id))
    conversation_id = first[-1][1]["conversation_id"]
    ask_question(client, owner, "Mulțumesc", kb_id, conversation_id)

    # A doua cerere către model: regulile, schimbul anterior, întrebarea nouă.
    messages, _ = model.requests[1]
    assert [message["content"] for message in messages[1:]] == [
        "Salut",
        "Bună!",
        "Mulțumesc",
    ]
    conversation = client.get(
        f"/api/conversations/{conversation_id}", headers=owner["headers"]
    ).json()
    assert [message["question"] for message in conversation["messages"]] == [
        "Salut",
        "Mulțumesc",
    ]


def test_baza_altcuiva_primeste_404(monkeypatch):
    owner = new_account("intrebare-baza-proprietar@test.invalid")
    stranger = new_account("intrebare-baza-strain@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Întrebări: baza altcuiva")
    model = ScriptedModel()
    prepare(monkeypatch, model)

    response = ask_question(client, stranger, "Ce conține?", kb_id)

    assert response.status_code == 404
    # Modelul nici nu a fost întrebat.
    assert model.requests == []


def test_conversatia_altcuiva_primeste_404(monkeypatch):
    owner = new_account("intrebare-conv-proprietar@test.invalid")
    stranger = new_account("intrebare-conv-strain@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Întrebări: conversația altcuiva")
    stranger_kb_id = new_knowledge_base(client, stranger, "Întrebări: a străinului")
    prepare(monkeypatch, ScriptedModel(reply_text("Bună!")))
    events = read_events(ask_question(client, owner, "Salut", kb_id))
    conversation_id = events[-1][1]["conversation_id"]

    read = client.get(
        f"/api/conversations/{conversation_id}", headers=stranger["headers"]
    )
    # Străinul încearcă să continue conversația, cu baza lui.
    continued = ask_question(client, stranger, "Și?", stranger_kb_id, conversation_id)

    assert read.status_code == 404
    assert continued.status_code == 404


def test_lista_are_doar_conversatiile_contului(monkeypatch):
    owner = new_account("intrebare-lista@test.invalid")
    other = new_account("intrebare-lista-altul@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Întrebări: lista")
    other_kb_id = new_knowledge_base(client, other, "Întrebări: lista altuia")
    prepare(
        monkeypatch,
        ScriptedModel(reply_text("Bună!"), reply_text("Bună!"), reply_text("Bună!")),
    )
    ask_question(client, owner, "Prima", kb_id)
    ask_question(client, owner, "A doua", kb_id)
    ask_question(client, other, "A altuia", other_kb_id)

    response = client.get("/api/conversations", headers=owner["headers"])

    assert response.status_code == 200
    # Cea mai recentă prima.
    titles = [item["title"] for item in response.json()["conversations"]]
    assert titles == ["A doua", "Prima"]


def test_modelul_cazut_da_eveniment_de_eroare_si_nu_salveaza(monkeypatch):
    owner = new_account("intrebare-cazut@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Întrebări: model căzut")
    prepare(monkeypatch, ScriptedModel())

    def refused(messages, tools=None):
        raise ConnectionRefusedError

    monkeypatch.setattr(ask, "chat", refused)

    response = ask_question(client, owner, "Salut", kb_id)

    # Codul 200 a plecat cu începutul răspunsului; eroarea vine ca eveniment.
    assert response.status_code == 200
    assert read_events(response) == [
        ("error", {"detail": "Asistentul nu e disponibil acum."})
    ]
    conversations = client.get("/api/conversations", headers=owner["headers"])
    assert conversations.json()["conversations"] == []
