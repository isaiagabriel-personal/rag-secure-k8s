"""Testul etapei de indexare (funcția index din app/main.py).

O versiune cu paginile deja scrise primește mesajul din coada ingest, ca după
o încercare oprită între cele două etape. Serviciul embed e înlocuit cu o
funcție care întoarce vectori fixi și ține minte ce texte a primit, deci
testul nu are nevoie de model.

Are nevoie de o bază de date PostgreSQL cu migrările aplicate. Se rulează cu:
scripts/test-worker.sh
"""

import pytest

from app import main
from app.jobs import finish_ocr
from app.pdf_text import Page
from common.memory_queue import MemoryQueue
from tests.helpers import fake_embed, new_version, read_chunks, read_state


def test_o_versiune_cu_textul_scos_e_doar_indexata(monkeypatch):
    # Prima pagină e suspectă. Cu carantina oprită, versiunea trece la
    # indexare, ca testul să poată verifica semnul pus pe fragmente.
    monkeypatch.setenv("QUARANTINE_ENABLED", "false")
    version_id = new_version()
    # Paginile, scrise de etapa ocr. Page primește textul, motivele de
    # suspiciune și titlurile paginii. A doua pagină are două secțiuni.
    finish_ocr(
        version_id,
        [
            Page(
                "1. Diagnostic\nSe face ecografie.", ["text ascuns"], ["1. Diagnostic"]
            ),
            Page(
                "Se măsoară tensiunea.\n2. Tratament\nSe dă bisoprolol.",
                [],
                ["2. Tratament"],
            ),
        ],
    )
    # Textele primite de embed, în ordinea cererilor.
    sent = []

    def recording_embed(texts, beat):
        sent.extend(texts)
        return fake_embed(texts, beat)

    # PDF-ul nu mai e citit: dacă etapa ocr ar rula din nou, testul cade.
    def read_pages_again(*args):
        raise AssertionError("PDF-ul a fost citit din nou.")

    monkeypatch.setattr(main, "embed", recording_embed)
    monkeypatch.setattr(main, "embed_ready", lambda: None)
    monkeypatch.setattr(main, "read_pages", read_pages_again)
    queue = MemoryQueue()
    queue.publish("ingest", {"version_id": str(version_id)})

    main.work_once(queue)

    chunks = read_chunks(version_id)
    assert [(chunk.page_no, chunk.title) for chunk in chunks] == [
        (1, "Document de test > 1. Diagnostic"),
        (2, "Document de test > 2. Tratament"),
    ]
    # Textul primei secțiuni continuă pe pagina a doua.
    assert "Se măsoară tensiunea." in chunks[0].text
    # Doar prima secțiune are text de pe pagina suspectă.
    assert [chunk.suspicious for chunk in chunks] == [True, False]
    # Fiecare titlu e cerut o singură dată, înaintea fragmentelor.
    assert sent[:2] == [
        "Document de test > 1. Diagnostic",
        "Document de test > 2. Tratament",
    ]
    assert len(sent) == 4
    state = read_state(version_id, "index")
    assert state.version_status == "ready"
    assert state.job_status == "done"
    assert queue.unconfirmed == {}


def test_un_embed_oprit_nu_consuma_incercarile(monkeypatch):
    version_id = new_version()
    finish_ocr(version_id, [Page("Se face ecografie.", [], [])])

    def embed_stopped():
        raise ConnectionRefusedError("embed nu răspunde")

    monkeypatch.setattr(main, "embed_ready", embed_stopped)
    queue = MemoryQueue()
    queue.publish("ingest", {"version_id": str(version_id)})

    with pytest.raises(ConnectionRefusedError):
        main.work_once(queue)

    # Jobul index n-a fost atins: nicio încercare numărată.
    state = read_state(version_id, "index")
    assert state.job_status == "queued"
    assert state.attempts == 0
    # Mesajul a rămas neconfirmat: RabbitMQ îl livrează din nou.
    assert len(queue.unconfirmed) == 1
