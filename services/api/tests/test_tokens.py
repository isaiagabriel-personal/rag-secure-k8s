"""Testele pentru tokenul de acces.

Se rulează cu: uv run pytest   (din services/api)
"""

import os
import secrets
from datetime import UTC, datetime, timedelta

import jwt

from app.tokens import create_access_token, read_access_token

# Cheie de probă, generată la fiecare rulare a testelor: 32 de octeți
# aleatori, ca cea din cluster.
os.environ["JWT_SIGNING_KEY"] = secrets.token_hex(32)


def test_tokenul_creat_este_citit():
    token = create_access_token("utilizator-1")
    assert read_access_token(token) == "utilizator-1"


def test_tokenul_cu_alt_utilizator_in_el_este_refuzat():
    # Falsificarea de care apără semnătura: conținutul e înlocuit cu al altui
    # utilizator, iar semnătura rămâne cea veche.
    header, _, signature = create_access_token("utilizator-1").split(".")
    _, other_payload, _ = create_access_token("utilizator-2").split(".")
    forged_token = f"{header}.{other_payload}.{signature}"
    assert read_access_token(forged_token) is None


def test_tokenul_semnat_cu_alta_cheie_este_refuzat():
    expires_at = datetime.now(UTC) + timedelta(minutes=15)
    token = jwt.encode(
        {"sub": "utilizator-1", "exp": expires_at},
        secrets.token_hex(32),
        algorithm="HS256",
    )
    assert read_access_token(token) is None


def test_tokenul_expirat_este_refuzat():
    # Semnat cu cheia bună, dar cu expirarea în trecut.
    expired_at = datetime.now(UTC) - timedelta(minutes=1)
    token = jwt.encode(
        {"sub": "utilizator-1", "exp": expired_at},
        os.environ["JWT_SIGNING_KEY"],
        algorithm="HS256",
    )
    assert read_access_token(token) is None
