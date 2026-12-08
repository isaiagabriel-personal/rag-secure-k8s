"""Serviciul worker: procesează în fundal, fără să primească cereri de la clienți.

Are două părți care rulează în același proces:

- bucla de lucru: ia pe rând mesajele din coada ingest și le prelucrează;
- un server HTTP mic, doar pentru infrastructură:
    /healthz  liveness: „bucla de lucru mai înaintează?"
    /metrics  contoare citite de Prometheus

Pornit cu: python -m app.main
"""

import signal
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest

from app.messages import open_queue

# Portul serverului de infrastructură. Diferit de 8000, portul lui api,
# ca cele două servicii să poată rula simultan pe același calculator.
PORT = 9000
# După câte secunde fără niciun pas terminat bucla e socotită blocată.
STALLED_AFTER_SECONDS = 30

# Câți pași a terminat bucla de la pornirea procesului.
LOOP_ITERATIONS = Counter(
    "worker_loop_iterations_total",
    "Pași terminați de bucla de lucru.",
)


class Heartbeat:
    """Ține minte când a terminat bucla ultimul pas."""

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
    """Un pas al buclei: ia un mesaj din coada ingest și îl prelucrează.

    queue e coada de mesaje: RabbitQueue în cluster, MemoryQueue în teste.
    """
    # receive așteaptă câteva secunde un mesaj. Între doi pași nu e nevoie de
    # altă pauză: când coada e goală, așteptarea se face aici.
    message = queue.receive("ingest")
    if message is None:
        return
    # version_id e pus în mesaj de api, la încărcarea documentului.
    print(f"Mesaj primit pentru versiunea {message.content['version_id']}.")
    # Confirmarea vine după prelucrare: dacă procesul se oprește înainte de
    # ea, RabbitMQ pune mesajul înapoi în coadă și îl livrează din nou.
    queue.ack(message)


def run_loop(stop, queue):
    """Repetă pașii până când se cere oprirea."""
    while not stop.is_set():
        work_once(queue)
        LOOP_ITERATIONS.inc()
        heartbeat.beat()


def main():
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
