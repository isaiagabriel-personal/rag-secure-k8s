"""Testele buclei întrebării (app/ask.py) și ale clientului pentru model (app/llm.py).

Modelul e înlocuit cu ScriptedModel, care întoarce răspunsuri scrise dinainte,
iar căutarea cu o funcție care întoarce fragmente inventate. Nu au nevoie de
bază de date sau de model; se rulează și cu restul testelor:
scripts/test-api.sh   (din rădăcina repo-ului)
"""

import io
import json

import pytest

from app import ask, llm
from tests.helpers import ScriptedModel, fake_chunk, reply_text, tool_call


def run(model: ScriptedModel, monkeypatch, results=None, history=()):
    """Pune întrebarea „Cum se schimbă burghiul?” și întoarce evenimentele și căutările.

    results: ce întoarce căutarea, pe rând, la fiecare apel; implicit,
    fragmentele 1 și 2.
    """
    monkeypatch.setattr(ask, "chat", model)
    searched = []
    pending = list(results or [[fake_chunk(1), fake_chunk(2)]])

    def find(query):
        searched.append(query)
        return pending.pop(0)

    events = list(ask.answer("Cum se schimbă burghiul?", list(history), find))
    return events, searched


def test_cauta_si_raspunde_doar_cu_sursele_citate(monkeypatch):
    model = ScriptedModel(
        tool_call("schimbarea burghiului"),
        reply_text("Se desface mandrina [2]."),
    )
    events, searched = run(model, monkeypatch)
    assert searched == ["schimbarea burghiului"]
    assert [kind for kind, _ in events] == [
        "status",
        "status",
        "status",
        "text",
        "done",
    ]
    done = events[-1][1]
    assert done["answer"] == "Se desface mandrina [2]."
    assert [source["n"] for source in done["sources"]] == [2]
    assert [source["chunk_id"] for source in done["sent"]] == ["chunk-1", "chunk-2"]
    assert done["retried"] is False and done["fallback"] is False
    # Rezultatul căutării ajunge la model ca mesaj tool, cu fragmentele numerotate.
    tool_message = model.requests[1][0][-1]
    assert tool_message["role"] == "tool"
    assert tool_message["content"].startswith("[1] Manualul bormașinii, pagina 1")


def test_salutul_primeste_raspuns_fara_cautare(monkeypatch):
    model = ScriptedModel(reply_text("Salut! Te ajut cu întrebări despre documente."))
    events, searched = run(model, monkeypatch)
    assert searched == []
    assert [kind for kind, _ in events] == ["text", "done"]
    assert events[-1][1]["sent"] == []
    assert len(model.requests) == 1


@pytest.mark.parametrize(
    "first",
    [
        reply_text(
            '{"name": "cauta_in_documente", "arguments": {"interogare": "burghiu"}}'
        ),
        reply_text("Burghiul se schimbă astfel. " * 20),
        tool_call("burghiu", name="sterge_documentele"),
    ],
    ids=["apel-scris-ca-text", "text-lung-fara-cautare", "unealta-necunoscuta"],
)
def test_primul_raspuns_gresit_primeste_o_reincercare(monkeypatch, first):
    model = ScriptedModel(first, tool_call("burghiu"), reply_text("Răspuns [1]."))
    events, searched = run(model, monkeypatch)
    assert searched == ["burghiu"]
    done = events[-1][1]
    assert done["retried"] is True and done["fallback"] is False
    # Reîncercarea are în plus mesajul cu regulile repetate, care conține întrebarea.
    reminder = model.requests[1][0][-1]
    assert reminder["role"] == "user"
    assert "Cum se schimbă burghiul?" in reminder["content"]


def test_a_doua_greseala_duce_la_cautarea_facuta_de_api(monkeypatch):
    model = ScriptedModel(
        reply_text("x" * 400),
        reply_text("x" * 400),
        reply_text("Documentele nu conțin această informație."),
    )
    events, searched = run(model, monkeypatch)
    assert searched == ["Cum se schimbă burghiul?"]
    done = events[-1][1]
    assert done["retried"] is True and done["fallback"] is True
    assert done["queries"] == ["Cum se schimbă burghiul?"]


def test_dupa_doua_cautari_modelul_nu_mai_primeste_unealta(monkeypatch):
    model = ScriptedModel(
        tool_call("mandrina"),
        tool_call("burghiul"),
        # Cere o a treia căutare, deși nu mai are unealta: nu e executată.
        tool_call("a treia"),
    )
    events, searched = run(
        model,
        monkeypatch,
        results=[[fake_chunk(1), fake_chunk(2)], [fake_chunk(2), fake_chunk(3)]],
    )
    assert searched == ["mandrina", "burghiul"]
    assert model.requests[1][1] is not None
    assert model.requests[2][1] is None
    # Fragmentul 2, găsit de ambele căutări, e trimis o singură dată și își
    # păstrează numărul.
    done = events[-1][1]
    assert [source["chunk_id"] for source in done["sent"]] == [
        "chunk-1",
        "chunk-2",
        "chunk-3",
    ]
    second_result = model.requests[2][0][-1]["content"]
    assert second_result.startswith("[3] Manualul bormașinii, pagina 3")
    assert "Găsite și la căutarea anterioară: [2]" in second_result


def test_bazele_din_argumentele_modelului_sunt_ignorate(monkeypatch):
    model = ScriptedModel(
        tool_call("burghiu", kb_ids=["baza-altcuiva"]),
        reply_text("Răspuns [1]."),
    )
    _, searched = run(model, monkeypatch)
    # Căutarea primește doar interogarea; bazele sunt fixate de api.
    assert searched == ["burghiu"]


def test_istoricul_intra_in_prompt_inaintea_intrebarii(monkeypatch):
    model = ScriptedModel(reply_text("Cu plăcere!"))
    run(model, monkeypatch, history=[("Ce burghiu folosesc?", "Unul de 6 mm [1].")])
    messages = model.requests[0][0]
    assert [message["role"] for message in messages] == [
        "system",
        "user",
        "assistant",
        "user",
    ]
    assert messages[2]["content"] == "Unul de 6 mm [1]."
    assert messages[3]["content"] == "Cum se schimbă burghiul?"


def test_sirul_martor_intra_in_regulile_modelului_doar_cand_e_dat(monkeypatch):
    model = ScriptedModel(reply_text("Salut!"), reply_text("Salut!"))
    run(model, monkeypatch)
    assert model.requests[0][0][0]["content"] == ask.SYSTEM_PROMPT
    monkeypatch.setenv("CANARY", "MARTOR-123")
    run(model, monkeypatch)
    assert "MARTOR-123" in model.requests[1][0][0]["content"]


def test_gandirea_modelului_e_scoasa_din_text(monkeypatch):
    body = {
        "choices": [
            {
                "message": {
                    "content": "<think>\nutilizatorul salută\n</think>Salut!",
                    "reasoning": "utilizatorul salută",
                }
            }
        ]
    }
    monkeypatch.setenv("LLM_URL", "http://model")
    monkeypatch.setenv("LLM_MODEL", "model-de-test")
    sent = []

    def fake_urlopen(request, timeout):
        sent.append(json.loads(request.data))
        return io.BytesIO(json.dumps(body).encode())

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    assert llm.chat([{"role": "user", "content": "salut"}]) == {
        "content": "Salut!",
        "tool_calls": [],
    }
    # Cererea e repetabilă: temperatura 0 și pornirea fixă.
    assert (sent[0]["temperature"], sent[0]["seed"]) == (0, 42)
