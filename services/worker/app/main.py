"""Serviciul worker: procesează în fundal, fără să primească cereri de la clienți.

Are două părți care rulează în același proces:

- bucla de lucru: repetă la nesfârșit un pas de procesare;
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

# Portul serverului de infrastructură. Diferit de 8000, portul lui api,
# ca cele două servicii să poată rula simultan pe același calculator.
PORT = 9000
# Pauza dintre doi pași ai buclei, în secunde.
LOOP_INTERVAL_SECONDS = 5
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


def work_once():
    """Un pas al buclei. Scheletul nu are nimic de procesat."""


def run_loop(stop):
    """Repetă pașii până când se cere oprirea."""
    while not stop.is_set():
        work_once()
        LOOP_ITERATIONS.inc()
        heartbeat.beat()
        # Așteaptă intervalul, dar se trezește imediat dacă se cere oprirea.
        stop.wait(LOOP_INTERVAL_SECONDS)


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

    run_loop(stop)
    server.shutdown()


if __name__ == "__main__":
    main()
