"""Tranzacțiile făcute în numele unui cont.

PostgreSQL filtrează documentele, versiunile, paginile și fragmentele după
contul din setarea app.user_id (Row-Level Security, migrarea 0012). Rutele
care au un cont autentificat își deschid tranzacțiile prin user_transaction,
care pune setarea; o tranzacție deschisă altfel nu vede niciun astfel de rând.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, Row, text

from common.database import get_engine


# contextmanager: funcția se folosește cu „with"; codul de dinainte de yield
# rulează la intrarea în bloc, iar conexiunea dată de yield ajunge după „as".
@contextmanager
def user_transaction(user: Row) -> Iterator[Connection]:
    """Deschide o tranzacție în care PostgreSQL știe ce cont întreabă.

    Se folosește ca get_engine().begin(): with user_transaction(user) as connection.
    """
    with get_engine().begin() as connection:
        # set_config(nume, valoare, true): setarea ține doar până la sfârșitul
        # tranzacției, deci nu rămâne pe conexiune pentru cererea următoare.
        # SET LOCAL ar face la fel, dar nu primește valoarea ca parametru.
        connection.execute(
            text("SELECT set_config('app.user_id', :user_id, true)"),
            {"user_id": str(user.id)},
        )
        yield connection
