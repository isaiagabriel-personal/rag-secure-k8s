"""Coadă de mesaje ținută în memorie, folosită doar de teste.

Are aceleași metode ca RabbitQueue din message_queue.py, deci un test o poate
da codului în locul cozii reale.
"""

import json
import time

from common.message_queue import Message


class MemoryQueue:
    """Coadă ținută în memorie, pentru teste. Nu are nevoie de RabbitMQ."""

    def __init__(self):
        # Mesajele care așteaptă: numele cozii -> lista de mesaje, ca text JSON.
        self.waiting = {}
        # Mesajele livrate și încă neconfirmate: numărul livrării -> mesajul.
        self.unconfirmed = {}
        # Numărul ultimei livrări; crește cu unu la fiecare mesaj livrat.
        self.last_delivery_tag = 0

    def publish(self, queue_name: str, content: dict) -> None:
        """Pune un mesaj în coada dată."""
        # Conținutul se scrie ca text JSON, la fel ca atunci când pleacă spre
        # RabbitMQ. Un conținut care nu se poate scrie ca JSON dă eroare aici.
        text = json.dumps(content)
        if queue_name not in self.waiting:
            self.waiting[queue_name] = []
        self.waiting[queue_name].append(text)

    def receive(self, queue_name: str) -> Message | None:
        """Scoate următorul mesaj din coada dată. Întoarce None dacă e goală."""
        if not self.waiting.get(queue_name):
            return None
        # Cel mai vechi mesaj iese primul.
        text = self.waiting[queue_name].pop(0)
        self.last_delivery_tag = self.last_delivery_tag + 1
        message = Message(json.loads(text), self.last_delivery_tag)
        self.unconfirmed[message.delivery_tag] = message
        return message

    def keep_alive(self, seconds: float) -> None:
        """Nu are conexiune de ținut în viață; așteaptă puțin, ca bucla care o
        cheamă să nu țină procesorul ocupat."""
        time.sleep(0.01)

    def ack(self, message: Message) -> None:
        """Confirmă că mesajul a fost prelucrat."""
        del self.unconfirmed[message.delivery_tag]

    def close(self) -> None:
        """Nu are ce închide; există ca să aibă aceleași metode ca RabbitQueue."""
