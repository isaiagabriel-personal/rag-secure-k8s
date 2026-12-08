"""Legătura cu RabbitMQ, coada din care workerul își ia de lucru.

Variabilele de mediu citite:

    RABBITMQ_HOST      numele sau adresa serverului RabbitMQ
    RABBITMQ_PORT      portul serverului
    RABBITMQ_USER      utilizatorul RabbitMQ
    RABBITMQ_PASSWORD  parola lui
"""

import os

from common.message_queue import RabbitQueue


def open_queue() -> RabbitQueue:
    """Deschide o conexiune cu RabbitMQ. Cine o cere o închide cu close.

    Workerul o deschide o singură dată, la pornire, și o ține cât rulează.
    Dacă legătura se rupe, procesul se oprește cu eroare, iar Kubernetes
    repornește containerul, care se conectează din nou.
    """
    return RabbitQueue(
        host=os.environ["RABBITMQ_HOST"],
        port=int(os.environ["RABBITMQ_PORT"]),
        user=os.environ["RABBITMQ_USER"],
        password=os.environ["RABBITMQ_PASSWORD"],
    )
