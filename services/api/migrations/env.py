"""Punctul de pornire al migrărilor.

Alembic rulează acest fișier la fiecare comandă (alembic upgrade, alembic
downgrade, ...). Fișierul deschide conexiunea la baza de date și îi dă lui
Alembic controlul, ca să aplice migrările din dosarul versions/.
"""

import logging

from alembic import context
from sqlalchemy import create_engine, pool

from common.database import database_url

# Afișează mesajele Alembic, de exemplu ce migrare rulează. Fără aceste linii
# comenzile ar lucra fără să scrie nimic pe ecran.
logging.basicConfig(format="%(levelname)s %(message)s")
logging.getLogger("alembic").setLevel(logging.INFO)

# „Motorul" este obiectul SQLAlchemy care știe adresa bazei și deschide
# conexiuni către ea. NullPool înseamnă că nu păstrează conexiuni deschise
# pentru refolosire: o migrare rulează o dată și se termină.
engine = create_engine(database_url(), poolclass=pool.NullPool)

with engine.connect() as connection:
    # Îi spune lui Alembic pe ce conexiune să lucreze.
    context.configure(connection=connection)
    # Migrările rulează într-o tranzacție: dacă una eșuează la jumătate,
    # baza rămâne cum era înainte.
    with context.begin_transaction():
        context.run_migrations()
