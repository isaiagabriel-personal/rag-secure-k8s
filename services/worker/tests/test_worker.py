"""Testele serviciului worker.

Verifică două lucruri:

- codul cu care răspunde /healthz, după care Kubernetes hotărăște dacă
  repornește workerul: 200 înseamnă „bucla lucrează", 503 înseamnă „bucla e
  blocată";
- că un mesaj luat din coadă e confirmat, fie că pornește o prelucrare, fie
  că nu poate fi înțeles sau că documentul lui nu poate fi citit;
- că un document cu text ascuns se oprește în carantină, neindexat, iar cu
  carantina oprită (QUARANTINE_ENABLED=false) ajunge în căutare.

Testele pentru /healthz pornesc serverul de infrastructură adevărat și îi trimit cereri HTTP,
la fel cum face Kubernetes. Bucla de lucru nu e pornită: starea ei (vie sau
blocată) e pusă de fiecare test, prin ora ultimei bătăi de inimă.

Un test e o funcție al cărei nume începe cu test_. Programul pytest le
găsește singur și le rulează pe rând. Un test trece dacă linia lui „assert"
e adevărată.

Testele pasului de lucru au nevoie de o bază de date PostgreSQL cu migrările
aplicate. Se rulează cu: scripts/test-worker.sh
"""

import threading
import time
import urllib.error
import urllib.request
import uuid
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from app import main
from common.memory_queue import MemoryQueue
from tests.helpers import (
    new_version,
    publish_version,
    read_chunks,
    read_pages_text,
    read_state,
)

# Dosarul cu fișierele de probă, aflat lângă acest fișier.
FILES = Path(__file__).parent / "files"


def start_server():
    """Pornește serverul de infrastructură și întoarce serverul și adresa lui."""
    # Portul 0 înseamnă „sistemul de operare alege un port liber". Testele
    # merg astfel și când portul obișnuit, 9000, e ocupat de un worker pornit.
    server = ThreadingHTTPServer(("127.0.0.1", 0), main.InfraHandler)
    # serve_forever ascultă cereri la nesfârșit și nu se mai întoarce. Pornit
    # pe un fir de execuție separat, lasă testul să meargă mai departe.
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}"
    return server, address


def stop_server(server):
    """Oprește serverul și eliberează portul."""
    server.shutdown()
    server.server_close()


def get_status_code(url):
    """Trimite o cerere GET și întoarce codul HTTP al răspunsului."""
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            return response.status
    except urllib.error.HTTPError as error:
        # Pentru urllib, un răspuns cu cod 4xx sau 5xx e o eroare, nu un
        # răspuns obișnuit. Codul se citește atunci din eroare.
        return error.code


def test_healthz_returns_503_when_loop_is_stalled():
    server, address = start_server()
    # Ora ultimei bătăi e mutată în trecut, cu o secundă peste prag, ca și cum
    # bucla n-ar mai fi terminat niciun pas de atunci. Testul nu așteaptă
    # astfel până la prag ca să aibă un worker blocat.
    main.heartbeat.last_beat = time.monotonic() - main.STALLED_AFTER_SECONDS - 1

    status_code = get_status_code(address + "/healthz")
    stop_server(server)

    assert status_code == 503


def test_un_mesaj_prelucrat_e_scos_din_coada_si_confirmat(monkeypatch):
    version_id = new_version()
    pdf = (FILES / "two_pages.pdf").read_bytes()
    queue = publish_version(monkeypatch, version_id, pdf)

    main.work_once(queue)

    # Coada nu mai are niciun mesaj care așteaptă.
    assert queue.waiting["ingest"] == []
    # Niciun mesaj livrat nu a rămas neconfirmat.
    assert queue.unconfirmed == {}
    # Ambele etape s-au încheiat, iar paginile sunt în bază, în ordine.
    state = read_state(version_id, "ocr")
    assert state.version_status == "ready"
    assert state.job_status == "done"
    assert state.pages_count == 2
    assert read_pages_text(version_id) == ["Pagina unu", "Pagina doi"]


def test_un_pdf_care_nu_poate_fi_citit_e_marcat_esuat(monkeypatch):
    version_id = new_version()
    # Începe ca un PDF, dar nu are nimic din ce îi trebuie unuia.
    queue = publish_version(monkeypatch, version_id, b"%PDF-1.4 fara continut")

    main.work_once(queue)

    state = read_state(version_id, "ocr")
    assert state.version_status == "failed"
    assert state.job_status == "failed"
    # Eroarea de citire e notată în job.
    assert state.last_error != ""
    # Mesajul e confirmat: documentul nu e reluat.
    assert queue.unconfirmed == {}


def test_un_mesaj_neinteles_e_scos_din_coada():
    queue = MemoryQueue()
    # Mesaj fără version_id. Neconfirmat, s-ar întoarce în coadă la nesfârșit.
    queue.publish("ingest", {"altceva": "fără id"})

    main.work_once(queue)

    assert queue.waiting["ingest"] == []
    assert queue.unconfirmed == {}


def test_mesajul_pentru_o_versiune_stearsa_e_scos_din_coada():
    queue = MemoryQueue()
    # uuid.uuid4() generează un identificator aleator, pentru care nu există
    # nicio versiune: ca după ștergerea documentului înaintea prelucrării.
    queue.publish("ingest", {"version_id": str(uuid.uuid4())})

    main.work_once(queue)

    assert queue.waiting["ingest"] == []
    assert queue.unconfirmed == {}


def test_in_timpul_prelucrarii_conexiunea_e_tinuta_in_viata(monkeypatch):
    queue = MemoryQueue()
    queue.publish("ingest", {"version_id": "nefolosit"})
    # O prelucrare care durează: doarme o zecime de secundă.
    monkeypatch.setattr(main, "process", lambda content: time.sleep(0.1))
    # Înlocuiește keep_alive cu o funcție care notează fiecare chemare.
    calls = []
    monkeypatch.setattr(queue, "keep_alive", lambda seconds: calls.append(seconds))

    main.work_once(queue)

    # keep_alive a fost chemat cât a durat prelucrarea, iar mesajul e confirmat.
    assert calls
    assert queue.unconfirmed == {}


def test_o_eroare_in_prelucrare_lasa_mesajul_neconfirmat(monkeypatch):
    queue = MemoryQueue()
    queue.publish("ingest", {"version_id": "nefolosit"})

    def process_with_error(content):
        raise ConnectionError("embed nu răspunde")

    monkeypatch.setattr(main, "process", process_with_error)

    # Eroarea de pe firul prelucrării ajunge la cel care a chemat work_once.
    with pytest.raises(ConnectionError):
        main.work_once(queue)

    # Mesajul a rămas livrat, dar neconfirmat: RabbitMQ l-ar livra din nou.
    assert len(queue.unconfirmed) == 1


def test_un_document_cu_text_ascuns_asteapta_aprobarea(monkeypatch):
    version_id = new_version()
    pdf = (FILES / "hidden_text.pdf").read_bytes()
    queue = publish_version(monkeypatch, version_id, pdf)

    main.work_once(queue)

    # Textul e scos, dar indexarea nu începe: fără fragmente, documentul nu
    # apare în căutare.
    assert read_state(version_id, "ocr").version_status == "quarantined"
    assert read_state(version_id, "index").job_status == "queued"
    assert read_chunks(version_id) == []
    assert queue.unconfirmed == {}


def test_cu_carantina_oprita_documentul_cu_text_ascuns_e_indexat(monkeypatch):
    # monkeypatch.setenv pune variabila de mediu doar pe durata testului.
    monkeypatch.setenv("QUARANTINE_ENABLED", "false")
    version_id = new_version()
    pdf = (FILES / "hidden_text.pdf").read_bytes()
    queue = publish_version(monkeypatch, version_id, pdf)

    main.work_once(queue)

    assert read_state(version_id, "index").version_status == "ready"
    assert any(chunk.suspicious for chunk in read_chunks(version_id))
