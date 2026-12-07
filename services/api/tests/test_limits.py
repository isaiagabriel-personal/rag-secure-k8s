"""Testele pentru verificările făcute înainte de primirea corpului cererii.

Au nevoie de o bază de date PostgreSQL cu migrările aplicate: ultimul test
lasă o cerere să treacă de aceste verificări și să ajungă la rută. Se rulează
cu: scripts/test-api.sh   (din rădăcina repo-ului)
"""

import uuid

from app.main import MAX_BODY_BYTES, MAX_PARALLEL_UPLOADS, upload_slots
from app.tokens import create_access_token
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


def test_incarcarea_peste_plafon_este_refuzata():
    # Token valid ca semnătură; contul din el nu trebuie să existe, fiindcă
    # cererea e judecată înaintea rutei.
    headers = {"Authorization": f"Bearer {create_access_token(str(uuid.uuid4()))}"}
    path = f"/api/knowledge-bases/{uuid.uuid4()}/documents"
    upload = {"file": ("document.pdf", b"%PDF-1.7 continut de proba")}
    # Ocupă toate locurile, ca și cum atâtea încărcări ar fi în lucru.
    for _ in range(MAX_PARALLEL_UPLOADS):
        upload_slots.acquire()
    try:
        response = client.post(path, files=upload, headers=headers)
    finally:
        for _ in range(MAX_PARALLEL_UPLOADS):
            upload_slots.release()
    assert response.status_code == 503
    # Cu locurile libere, aceeași cerere trece de plafon.
    assert client.post(path, files=upload, headers=headers).status_code != 503
