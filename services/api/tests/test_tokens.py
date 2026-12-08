"""Testele pentru tokenul de acces.

Se rulează cu: uv run pytest   (din services/api)
"""

import os
import secrets
from datetime import UTC, datetime, timedelta

import jwt

from app.tokens import read_access_token

# Cheie de probă, generată la fiecare rulare a testelor: 32 de octeți
# aleatori, ca cea din cluster.
os.environ["JWT_SIGNING_KEY"] = secrets.token_hex(32)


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
