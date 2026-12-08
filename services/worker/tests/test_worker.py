"""Testele serviciului worker.

Verifică două lucruri:

- codul cu care răspunde /healthz, după care Kubernetes hotărăște dacă
  repornește workerul: 200 înseamnă „bucla lucrează", 503 înseamnă „bucla e
  blocată";
- că un mesaj luat din coadă și prelucrat e și confirmat.

Testele pentru /healthz pornesc serverul de infrastructură adevărat și îi trimit cereri HTTP,
la fel cum face Kubernetes. Bucla de lucru nu e pornită: starea ei (vie sau
blocată) e pusă de fiecare test, prin ora ultimei bătăi de inimă.

Un test e o funcție al cărei nume începe cu test_. Programul pytest le
găsește singur și le rulează pe rând. Un test trece dacă linia lui „assert"
e adevărată.

Se rulează cu: uv run pytest   (din services/worker)
"""

import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from app import main
from common.memory_queue import MemoryQueue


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


def test_healthz_returns_200_when_loop_is_alive():
    server, address = start_server()
    # Bucla tocmai a terminat un pas.
    main.heartbeat.beat()

    status_code = get_status_code(address + "/healthz")
    stop_server(server)

    assert status_code == 200


def test_healthz_returns_503_when_loop_is_stalled():
    server, address = start_server()
    # Ora ultimei bătăi e mutată în trecut, cu o secundă peste prag, ca și cum
    # bucla n-ar mai fi terminat niciun pas de atunci. Testul nu așteaptă
    # astfel 30 de secunde ca să aibă un worker blocat.
    main.heartbeat.last_beat = time.monotonic() - main.STALLED_AFTER_SECONDS - 1

    status_code = get_status_code(address + "/healthz")
    stop_server(server)

    assert status_code == 503


def test_un_mesaj_prelucrat_e_scos_din_coada_si_confirmat():
    # MemoryQueue: coadă ținută în memorie, cu aceleași metode ca cea reală.
    queue = MemoryQueue()
    queue.publish("ingest", {"version_id": "00000000-0000-0000-0000-000000000001"})

    main.work_once(queue)

    # Coada nu mai are niciun mesaj care așteaptă.
    assert queue.waiting["ingest"] == []
    # Niciun mesaj livrat nu a rămas neconfirmat.
    assert queue.unconfirmed == {}
