"""Parolele: calculul amprentei și verificarea ei la autentificare."""

import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

# Obiectul care face calculul Argon2id, cu parametrii impliciți ai bibliotecii.
hasher = PasswordHasher()

# Amprenta unei parole aleatoare, pe care nu o știe nimeni. La autentificare,
# o adresă fără cont e comparată cu ea, ca răspunsul să dureze la fel ca
# pentru o adresă cu cont.
DUMMY_HASH = hasher.hash(secrets.token_hex(16))


def hash_password(password: str) -> str:
    """Întoarce amprenta parolei, textul păstrat în users.password_hash."""
    return hasher.hash(password)


def password_matches(password: str, password_hash: str) -> bool:
    """Spune dacă parola dată este cea din care a fost făcută amprenta."""
    try:
        hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    return True
