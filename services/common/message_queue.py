"""Coada de mesaje: prin ea își trimit serviciile de lucru unul altuia."""

import json

import pika

# Cozile aplicației. Sunt create la conectare, dacă nu există deja.
QUEUE_NAMES = ["ingest", "maintenance"]

# Cât așteaptă receive un mesaj înainte să întoarcă None.
WAIT_SECONDS = 5


class Message:
    """Un mesaj primit din coadă."""

    def __init__(self, content: dict, delivery_tag: int):
        # Conținutul mesajului, de exemplu {"document_id": "..."}.
        self.content = content
        # Numărul livrării, dat de coadă; cu el se confirmă prelucrarea.
        self.delivery_tag = delivery_tag


class RabbitQueue:
    """Coada reală: trimite și primește mesaje prin RabbitMQ."""

    def __init__(self, host: str, port: int, user: str, password: str):
        # Conexiunea: legătura de rețea cu RabbitMQ. Rămâne deschisă până la
        # close. Nu poate fi folosită din două fire de execuție deodată.
        self.connection = pika.BlockingConnection(
            pika.ConnectionParameters(
                host=host,
                port=port,
                credentials=pika.PlainCredentials(user, password),
            )
        )
        # Canalul: toate operațiile de mai jos se fac pe el.
        self.channel = self.connection.channel()
        # Cere RabbitMQ să confirme primirea fiecărui mesaj publicat. Fără
        # asta, publish s-ar întoarce înainte ca mesajul să fi ajuns.
        self.channel.confirm_delivery()
        # RabbitMQ trimite acestui program un singur mesaj odată și așteaptă
        # confirmarea lui înainte de următorul.
        self.channel.basic_qos(prefetch_count=1)
        for queue_name in QUEUE_NAMES:
            # durable=True: coada e scrisă pe disc și există și după
            # repornirea RabbitMQ.
            self.channel.queue_declare(queue=queue_name, durable=True)

    def publish(self, queue_name: str, content: dict) -> None:
        """Pune un mesaj în coada dată."""
        self.channel.basic_publish(
            # Exchange-ul fără nume duce mesajul direct în coada numită în
            # routing_key.
            exchange="",
            routing_key=queue_name,
            body=json.dumps(content),
            # Mesaj persistent: scris pe disc, rămâne după repornirea RabbitMQ.
            properties=pika.BasicProperties(delivery_mode=pika.DeliveryMode.Persistent),
            # Dacă nu există coada, publish dă eroare în loc să piardă mesajul.
            mandatory=True,
        )

    def receive(self, queue_name: str) -> Message | None:
        """Așteaptă un mesaj din coada dată. Întoarce None dacă nu vine niciunul."""
        # consume abonează programul la coadă și întoarce un generator: fiecare
        # next() dă următorul mesaj. La următoarele chemări, aceeași abonare e
        # continuată. Un program poate fi abonat la o singură coadă.
        messages = self.channel.consume(
            queue=queue_name, inactivity_timeout=WAIT_SECONDS
        )
        # Dacă nu vine niciun mesaj în WAIT_SECONDS, cele trei valori sunt None.
        # Liniuța din fața lui _properties arată că valoarea nu e folosită.
        method, _properties, body = next(messages)
        if method is None:
            return None
        return Message(json.loads(body), method.delivery_tag)

    def keep_alive(self, seconds: float) -> None:
        """Ascultă conexiunea câteva secunde și răspunde semnalelor de viață."""
        self.connection.process_data_events(time_limit=seconds)

    def ack(self, message: Message) -> None:
        """Confirmă că mesajul a fost prelucrat; RabbitMQ îl șterge din coadă."""
        self.channel.basic_ack(delivery_tag=message.delivery_tag)

    def close(self) -> None:
        """Închide conexiunea cu RabbitMQ."""
        self.connection.close()
