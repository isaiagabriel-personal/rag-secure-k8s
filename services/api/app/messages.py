"""Legătura cu RabbitMQ, coada prin care api dă de lucru serviciilor worker.

Variabilele de mediu citite:

    RABBITMQ_HOST      numele sau adresa serverului RabbitMQ
    RABBITMQ_PORT      portul serverului
    RABBITMQ_USER      utilizatorul RabbitMQ
    RABBITMQ_PASSWORD  parola lui
"""

import os

from common.message_queue import RabbitQueue


def open_queue() -> RabbitQueue:
    """Deschide o conexiune nouă cu RabbitMQ. Cine o cere o închide cu close.

    Conexiunea nu e ținută deschisă între cereri din două motive: RabbitMQ
    închide o conexiune pe care nu se lucrează, iar o conexiune nu poate fi
    folosită de două cereri în același timp.
    """
    return RabbitQueue(
        host=os.environ["RABBITMQ_HOST"],
        port=int(os.environ["RABBITMQ_PORT"]),
        user=os.environ["RABBITMQ_USER"],
        password=os.environ["RABBITMQ_PASSWORD"],
    )
