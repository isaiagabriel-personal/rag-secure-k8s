"""Testele pentru verificările făcute înainte de primirea corpului cererii.

Cererile sunt refuzate înaintea rutei, deci testele nu ating baza de date.
"""

import uuid

from app.main import MAX_BODY_BYTES
from tests.helpers import new_client

client = new_client()


def test_o_cerere_prea_mare_este_refuzata():
    # Parola face corpul cererii mai mare decât limita.
    response = client.post(
        "/api/auth/login",
        json={"email": "mare@test.invalid", "password": "x" * (MAX_BODY_BYTES + 1)},
    )
    assert response.status_code == 413


def test_o_cerere_fara_marime_anuntata_este_refuzata():
    # Un corp dat bucată cu bucată e trimis fără antetul Content-Length.
    def pieces():
        yield b'{"email": "bucati@test.invalid", '
        yield b'"password": "parola-de-proba-1"}'

    response = client.post(
        "/api/auth/login",
        content=pieces(),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 411


def test_incarcarea_fara_token_este_refuzata():
    response = client.post(
        f"/api/knowledge-bases/{uuid.uuid4()}/documents",
        files={"file": ("document.pdf", b"%PDF-1.7 continut de proba")},
    )
    assert response.status_code == 401
