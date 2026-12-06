"""Parolele: calculul amprentei și verificarea ei la autentificare."""

import secrets
import threading

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

# Obiectul care face calculul Argon2id, cu parametrii impliciți ai bibliotecii.
hasher = PasswordHasher()

# Câte calcule Argon2 pot rula în același timp în acest proces. Fiecare
# ocupă 64 MiB de memorie cât durează. Cu două, podul rămâne sub plafonul
# lui de memorie din chart (256 Mi): 79 MiB în repaus + 2 × 64 MiB.
MAX_PARALLEL_HASHES = 2

# Semaforul: numărătorul locurilor libere pentru calcul. Cine nu găsește
# loc așteaptă până se eliberează unul.
hash_slots = threading.Semaphore(MAX_PARALLEL_HASHES)

# Amprenta unei parole aleatoare, pe care nu o știe nimeni. La autentificare,
# o adresă fără cont e comparată cu ea, ca răspunsul să dureze la fel ca
# pentru o adresă cu cont.
DUMMY_HASH = hasher.hash(secrets.token_hex(16))


def hash_password(password: str) -> str:
    """Întoarce amprenta parolei, textul păstrat în users.password_hash."""
    # with ocupă un loc la intrare și îl eliberează la ieșire.
    with hash_slots:
        return hasher.hash(password)


def password_matches(password: str, password_hash: str) -> bool:
    """Spune dacă parola dată este cea din care a fost făcută amprenta."""
    try:
        # Locul e eliberat și când verify iese cu eroare.
        with hash_slots:
            hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    return True
