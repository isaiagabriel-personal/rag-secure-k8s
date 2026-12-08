"""Legătura cu baza de date: adresa ei și motorul de conexiuni.

Adresa e alcătuită din variabile de mediu.

Fiecare mediu (laptop, clusterul local, Azure) are altă adresă și altă parolă,
deci ele vin din afara codului. Fiecare serviciu se conectează cu utilizatorul
lui: api cu app_user, worker cu app_worker, migrările cu administratorul.
Variabilele citite:

    DB_HOST      numele sau adresa serverului PostgreSQL
    DB_PORT      portul serverului
    DB_NAME      numele bazei de date
    DB_USER      utilizatorul PostgreSQL
    DB_PASSWORD  parola lui
"""

import os

from sqlalchemy import URL, Engine, create_engine

# Motorul: ține conexiunile deschise către bază și le dă codului care le cere.
# Gol până la prima folosire.
engine = None


def database_url() -> URL:
    """Întoarce adresa de conectare la baza de date.

    Dacă lipsește o variabilă, os.environ[...] oprește programul cu o eroare
    care îi spune numele; e mai bine decât o conectare la o adresă ghicită.
    """
    # URL.create primește părțile adresei separat și le asamblează singur.
    # Avantaj față de o adresă scrisă ca text: o parolă cu semne speciale
    # (@, /, :) nu strică adresa.
    return URL.create(
        # Tipul bazei de date și driverul folosit: PostgreSQL, prin psycopg.
        drivername="postgresql+psycopg",
        host=os.environ["DB_HOST"],
        port=int(os.environ["DB_PORT"]),
        database=os.environ["DB_NAME"],
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
    )


def get_engine() -> Engine:
    """Întoarce motorul, creat la prima folosire.

    Se folosește așa: with get_engine().begin() as connection: ...
    La ieșirea din bloc, tot ce s-a executat e confirmat; dacă a apărut o
    eroare, e anulat.
    """
    global engine
    if engine is None:
        # pool_pre_ping: înainte să dea o conexiune, verifică dacă mai e vie;
        # una rămasă de dinaintea unei reporniri a bazei e înlocuită.
        engine = create_engine(database_url(), pool_pre_ping=True)
    return engine
