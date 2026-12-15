"""Serviciul worker: procesează în fundal, fără să primească cereri de la clienți.

Fiecare document trece prin două etape, făcute de același pod, una după alta:

    ocr    scoate textul paginilor din fișierul încărcat
    index  taie paginile în fragmente și le scrie cu vectorii lor

Are două părți care rulează în același proces:

- bucla de lucru: ia pe rând mesajele din coada ingest și le prelucrează;
- un server HTTP mic, doar pentru infrastructură:
    /healthz  liveness: „bucla de lucru mai înaintează?"
    /metrics  contoare citite de Prometheus

Pornit cu: python -m app.main
"""

import logging
import signal
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest

from app.chunking import split_document
from app.jobs import (
    fail_job,
    find_blob_path,
    find_status,
    finish_index,
    finish_ocr,
    read_stored_pages,
    start_job,
)
from app.messages import open_queue
from app.pdf_text import OCR_TIMEOUT, read_pages
from app.storage import get_blob_store
from common.embed import embed, embed_ready

# Obiectul prin care acest fișier scrie în jurnalul podului. __name__ e
# numele modulului.
log = logging.getLogger(__name__)

# Portul serverului de infrastructură. Diferit de 8000, portul lui api,
# ca cele două servicii să poată rula simultan pe același calculator.
PORT = 9000
# După câte secunde fără niciun pas terminat bucla e socotită blocată. Un pas
# e un mesaj, o pagină de document sau un lot de vectori. O pagină poate dura cât timpul maxim
# al celor două programe de OCR; peste el se adaugă o rezervă.
STALLED_AFTER_SECONDS = 2 * OCR_TIMEOUT + 30

# Câți pași a terminat bucla de la pornirea procesului.
LOOP_ITERATIONS = Counter(
    "worker_loop_iterations_total",
    "Pași terminați de bucla de lucru.",
)


class Heartbeat:
    """Ține minte când a terminat bucla ultimul pas: un mesaj, o pagină sau un lot."""

    def __init__(self):
        self.beat()

    def beat(self):
        # Ceas monoton: nu sare înainte sau înapoi când se schimbă ora sistemului.
        self.last_beat = time.monotonic()

    def is_alive(self):
        return time.monotonic() - self.last_beat < STALLED_AFTER_SECONDS


heartbeat = Heartbeat()


class InfraHandler(BaseHTTPRequestHandler):
    """Răspunde la cererile de infrastructură; orice altă cale primește 404."""

    def do_GET(self):
        if self.path == "/healthz":
            # Procesul poate fi pornit, dar cu bucla blocată; atunci răspunsul
            # e 503, iar Kubernetes repornește containerul.
            if heartbeat.is_alive():
                self._reply(200, "application/json", b'{"status":"ok"}')
            else:
                self._reply(503, "application/json", b'{"status":"stalled"}')
        elif self.path == "/metrics":
            self._reply(200, CONTENT_TYPE_LATEST, generate_latest())
        else:
            self._reply(404, "application/json", b'{"detail":"Not Found"}')

    def _reply(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        # Implicit, serverul scrie o linie pentru fiecare cerere. Probele și
        # Prometheus întreabă la câteva secunde și ar umple jurnalul.
        pass


def work_once(queue):
    """Un pas al buclei: ia un mesaj din coada ingest, îl prelucrează și îl confirmă.

    queue e coada de mesaje: RabbitQueue în cluster, MemoryQueue în teste.
    """
    # receive așteaptă câteva secunde un mesaj. Între doi pași nu e nevoie de
    # altă pauză: când coada e goală, așteptarea se face aici.
    message = queue.receive("ingest")
    if message is None:
        return
    # Prelucrarea poate dura minute și rulează pe un fir separat. Firul acesta
    # rămâne la conexiunea cu RabbitMQ și răspunde semnalelor ei de viață;
    # fără răspuns 60 de secunde, RabbitMQ închide conexiunea și dă mesajul
    # altui worker.
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(process, message.content)
        while not future.done():
            queue.keep_alive(seconds=1)
    # result aruncă aici eroarea prelucrării, dacă a avut una. Atunci
    # confirmarea nu mai e atinsă, iar RabbitMQ livrează mesajul din nou.
    future.result()
    queue.ack(message)


def process(content):
    """Duce versiunea numită în mesaj prin etapele care i-au rămas."""
    # version_id e pus în mesaj de api, la încărcare. Un mesaj fără el nu are
    # un job pe care să se numere încercările, deci nu e reluat.
    try:
        version_id = uuid.UUID(content["version_id"])
    except KeyError, ValueError:
        log.warning(f"Mesaj neînțeles: {content}")
        return
    status = find_status(version_id)
    if status is None:
        log.warning(f"Versiunea {version_id} nu mai există.")
        return
    # Textul nu e încă scos: întâi OCR-ul.
    if status in ("uploaded", "ocr_running"):
        if not extract(version_id):
            return
    # Textul e scos de o încercare anterioară, oprită înaintea indexării, se
    # trece direct la indexare. Orice altă stare vine de la un mesaj repetat
    # (ready, failed) sau așteaptă aprobarea proprietarului (quarantined): nu e
    # nimic de făcut. După aprobare, api trimite un mesaj nou, cu ocr_done.
    elif status not in ("ocr_done", "indexing"):
        return
    index(version_id)


def extract(version_id: uuid.UUID) -> bool:
    """Scoate textul paginilor versiunii date și îl scrie în bază.

    Întoarce True dacă paginile sunt scrise și versiunea poate fi indexată.
    Întoarce False dacă versiunea a eșuat, a intrat în carantină sau nu mai e
    nimic de făcut.
    """
    blob_path = find_blob_path(version_id)
    # Versiunea a fost ștearsă între timp.
    if blob_path is None:
        return False
    # Fișier temporar în /tmp, șters la ieșirea din bloc.
    with tempfile.NamedTemporaryFile(suffix=".pdf") as pdf_file:
        # Descărcarea vine înaintea numărării încercării: o stocare care nu
        # răspunde nu consumă încercările documentului.
        get_blob_store().load(blob_path, pdf_file)
        # Scrie pe disc și ce a rămas în tamponul de scriere.
        pdf_file.flush()
        if not start_job(version_id, "ocr"):
            return False
        # Un PDF care nu poate fi citit dă aceeași eroare la orice reluare:
        # versiunea e marcată eșuată pe loc, cu eroarea notată. E prins orice
        # fel de eroare, fiindcă un fișier stricat poate opri citirea oriunde.
        try:
            # beat e dat fără paranteze: read_pages îl cheamă după fiecare
            # pagină, ca un document lung să nu pară o buclă blocată.
            pages = read_pages(pdf_file.name, heartbeat.beat)
        except Exception as error:
            # log.exception scrie și drumul erorii prin cod.
            log.exception(f"Versiunea {version_id} nu a putut fi citită.")
            # Din eroare se păstrează felul ei și cel mult 500 de caractere.
            fail_job(version_id, "ocr", f"{type(error).__name__}: {error}"[:500])
            return False
    # Baza cere cel puțin o pagină pe versiune.
    if not pages:
        fail_job(version_id, "ocr", "Documentul nu are nicio pagină.")
        return False
    # Scrierea în bază e în afara blocului try: dacă baza nu răspunde,
    # procesul se oprește, iar mesajul e livrat din nou.
    status = finish_ocr(version_id, pages)
    log.info(f"Versiunea {version_id}: {len(pages)} pagini scrise, starea {status}.")
    return status == "ocr_done"


def index(version_id: uuid.UUID) -> None:
    """Taie versiunea dată în fragmente și le scrie cu vectorii lor."""
    # Verificarea vine înaintea numărării încercării: un embed oprit nu consumă
    # încercările documentului. Eroarea oprește procesul, iar mesajul rămâne
    # în coadă până când embed răspunde.
    embed_ready()
    if not start_job(version_id, "index"):
        return
    document_title, pages = read_stored_pages(version_id)
    chunks = split_document(document_title, pages)
    # Fragmentele aceleiași secțiuni au același titlu: fiecare titlu e
    # vectorizat o singură dată, iar vectorul lui e copiat pe fiecare fragment.
    # Acoladele fac o mulțime, în care fiecare titlu apare o singură dată.
    titles = sorted({chunk.title for chunk in chunks})
    # zip pune perechi titlu - vector; dict le face căutabile după titlu.
    title_vectors = dict(zip(titles, embed(titles, heartbeat.beat)))
    # Vectorul unui fragment se calculează din titlu și text împreună.
    texts = [f"{chunk.title}\n{chunk.text}" for chunk in chunks]
    vectors = embed(texts, heartbeat.beat)
    # Dacă baza sau embed nu răspund, procesul se oprește cu eroare, iar
    # mesajul e livrat din nou; după MAX_ATTEMPTS încercări versiunea e eșuată.
    finish_index(version_id, chunks, vectors, title_vectors)
    log.info(f"Versiunea {version_id}: {len(chunks)} fragmente scrise.")


def run_loop(stop, queue):
    """Repetă pașii până când se cere oprirea."""
    while not stop.is_set():
        work_once(queue)
        LOOP_ITERATIONS.inc()
        heartbeat.beat()


def main():
    # Jurnalul: mesajele de la INFO în sus, cu ora și nivelul. Biblioteca de
    # stocare scrie la INFO o linie pentru fiecare cerere, deci rămâne la WARNING.
    logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("azure").setLevel("WARNING")

    stop = threading.Event()
    # La oprirea podului, Kubernetes trimite SIGTERM. Bucla își termină pasul
    # în curs și iese, în loc să fie întreruptă la jumătate.
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    # Ctrl+C, la rularea pe laptop.
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    server = ThreadingHTTPServer(("0.0.0.0", PORT), InfraHandler)
    # Serverul rulează pe un fir de execuție separat, ca să poată răspunde
    # și în timp ce bucla lucrează.
    threading.Thread(target=server.serve_forever, daemon=True).start()

    # O singură conexiune cu RabbitMQ, ținută cât rulează procesul.
    queue = open_queue()
    run_loop(stop, queue)
    queue.close()
    server.shutdown()


if __name__ == "__main__":
    main()
