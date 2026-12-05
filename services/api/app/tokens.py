"""Tokenul de acces: crearea lui la autentificare și verificarea la fiecare cerere.

Cheia de semnare vine din variabila de mediu JWT_SIGNING_KEY.
"""

import os
from datetime import UTC, datetime, timedelta

import jwt

# Câte minute e valabil un token de acces.
ACCESS_TOKEN_MINUTES = 15
# Algoritmul de semnare: HMAC-SHA256, cu aceeași cheie la semnare și la verificare.
ALGORITHM = "HS256"


def create_access_token(user_id: str) -> str:
    """Întoarce un token semnat care spune cine e utilizatorul și până când e valabil."""
    expires_at = datetime.now(UTC) + timedelta(minutes=ACCESS_TOKEN_MINUTES)
    # sub: utilizatorul căruia îi aparține tokenul; exp: momentul expirării.
    payload = {"sub": user_id, "exp": expires_at}
    return jwt.encode(payload, os.environ["JWT_SIGNING_KEY"], algorithm=ALGORITHM)


def read_access_token(token: str) -> str | None:
    """Întoarce id-ul utilizatorului din token, sau None dacă tokenul nu e valid."""
    try:
        payload = jwt.decode(
            token,
            os.environ["JWT_SIGNING_KEY"],
            # Singurul algoritm acceptat, oricare ar fi cel scris în token.
            algorithms=[ALGORITHM],
            # Un token fără utilizator sau fără expirare e refuzat.
            options={"require": ["sub", "exp"]},
        )
    except jwt.InvalidTokenError:
        # Semnătură greșită, token expirat, text stricat sau câmp lipsă.
        return None
    return payload["sub"]
