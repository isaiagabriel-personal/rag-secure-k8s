"""Comanda care creează contul de administrator.

Nu este o rută: se rulează de mână, în podul api, de cine are acces la
cluster. Adresa și numele afișat sunt argumente, iar parola e cerută la
tastatură, ca să nu rămână în istoricul terminalului:

    python -m app.create_admin adresa@exemplu.ro "Nume afișat"

În podul api, Python-ul cu bibliotecile aplicației e /app/.venv/bin/python.
"""

import getpass
import logging
import sys

from pydantic import ValidationError
from sqlalchemy import text

from app.auth import RegisterRequest
from app.passwords import hash_password
from common.database import get_engine

# Obiectul prin care acest fișier scrie mesaje. __name__ e numele modulului.
log = logging.getLogger(__name__)


def create_admin(email: str, display_name: str, password: str) -> bool:
    """Inserează contul de administrator.

    Întoarce False dacă adresa avea deja cont; contul existent rămâne
    neschimbat.
    """
    with get_engine().begin() as connection:
        # RETURNING id: baza întoarce rândul inserat. Dacă adresa exista,
        # ON CONFLICT DO NOTHING nu inserează nimic și nu se întoarce
        # niciun rând.
        row = connection.execute(
            text(
                "INSERT INTO users (email, display_name, password_hash, is_admin) "
                "VALUES (:email, :display_name, :password_hash, true) "
                "ON CONFLICT (email) DO NOTHING "
                "RETURNING id"
            ),
            {
                "email": email,
                "display_name": display_name,
                "password_hash": hash_password(password),
            },
        ).fetchone()
    return row is not None


def main() -> None:
    """Citește argumentele și parola, apoi creează contul."""
    # Mesajele de la INFO în sus sunt scrise la terminal, doar cu textul lor.
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # sys.argv: numele programului, urmat de argumentele din comandă.
    if len(sys.argv) != 3:
        sys.exit('Folosire: python -m app.create_admin adresa "Nume afișat"')
    # getpass nu afișează ce se tastează; de aceea parola e cerută de două ori.
    password = getpass.getpass("Parola: ")
    if password != getpass.getpass("Parola, încă o dată: "):
        sys.exit("Parolele nu coincid.")
    # Aceleași reguli ca la înregistrare: forma adresei și lungimile.
    try:
        account = RegisterRequest(
            email=sys.argv[1], display_name=sys.argv[2], password=password
        )
    except ValidationError as error:
        sys.exit(str(error))
    # Tabela users cere adresa cu litere mici.
    if create_admin(account.email.lower(), account.display_name, account.password):
        log.info("Contul de administrator a fost creat.")
    else:
        sys.exit("Adresa are deja cont. Nu am schimbat nimic.")


if __name__ == "__main__":
    main()
