"""Testele pentru rutele documentelor: încărcarea și citirea stării.

Au nevoie de o bază de date PostgreSQL cu migrările aplicate. Se rulează cu:
scripts/test-api.sh   (din rădăcina repo-ului)

Stocarea de fișiere și coada de mesaje sunt înlocuite cu variantele lor
ținute în memorie, deci testele nu au nevoie de Azurite și de RabbitMQ.
"""

import hashlib
import uuid

from app import documents
from common.memory_blob_store import MemoryBlobStore
from common.memory_queue import MemoryQueue
from tests.helpers import (
    add_member,
    count_documents,
    fail_indexing,
    find_job,
    find_jobs,
    find_versions,
    new_account,
    new_client,
    new_knowledge_base,
    quarantine,
    set_storage_limit,
)

client = new_client()


def use_memory_services(monkeypatch):
    """Face ruta să folosească o stocare și o coadă ținute în memorie; le întoarce.

    monkeypatch, primit de test de la pytest, înlocuiește o funcție pe durata
    unui test și o pune la loc la sfârșitul lui. lambda: store e o funcție
    fără nume care întoarce store.
    """
    store = MemoryBlobStore()
    queue = MemoryQueue()
    monkeypatch.setattr(documents, "get_blob_store", lambda: store)
    monkeypatch.setattr(documents, "open_queue", lambda: queue)
    return store, queue


def upload(account: dict, kb_id: str, content: bytes):
    """Încarcă un fișier cu conținutul dat, în numele contului dat."""
    return client.post(
        f"/api/knowledge-bases/{kb_id}/documents",
        files={"file": ("ghid.pdf", content)},
        headers=account["headers"],
    )


def test_proprietarul_incarca_un_document(monkeypatch):
    store, queue = use_memory_services(monkeypatch)
    owner = new_account("incarca-1@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Documente 1")
    content = b"%PDF-1.7 documentul unu"
    response = upload(owner, kb_id, content)
    assert response.status_code == 201
    # Rândul versiunii descrie fișierul primit și pe cel care l-a încărcat.
    version = find_versions(kb_id)[0]
    assert str(version.id) == response.json()["version_id"]
    assert version.sha256 == hashlib.sha256(content).hexdigest()
    assert version.size_bytes == len(content)
    assert version.status == "uploaded"
    assert str(version.uploaded_by) == owner["id"]
    # Fișierul e în stocare, la calea scrisă în rând.
    assert store.files[version.blob_path] == content
    # Ambele etape de prelucrare sunt în evidență, iar workerul e anunțat.
    jobs = [tuple(job) for job in find_jobs(version.id)]
    assert jobs == [("index", "queued"), ("ocr", "queued")]
    assert queue.receive("ingest").content == {"version_id": str(version.id)}


def test_numele_fisierului_nu_ajunge_in_calea_din_stocare(monkeypatch):
    store, _queue = use_memory_services(monkeypatch)
    owner = new_account("incarca-2@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Documente 2")
    client.post(
        f"/api/knowledge-bases/{kb_id}/documents",
        files={"file": ("../../etc/passwd", b"%PDF-1.7 documentul doi")},
        headers=owner["headers"],
    )
    version = find_versions(kb_id)[0]
    assert version.blob_path == f"{kb_id}/{version.document_id}/{version.id}.pdf"
    assert list(store.files) == [version.blob_path]


def test_un_editor_poate_incarca(monkeypatch):
    use_memory_services(monkeypatch)
    owner = new_account("incarca-3@test.invalid")
    editor = new_account("editor-incarca-3@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Documente 3")
    add_member(client, owner, kb_id, editor, "editor")
    response = upload(editor, kb_id, b"%PDF-1.7 documentul trei")
    assert response.status_code == 201


def test_un_cititor_nu_poate_incarca(monkeypatch):
    store, _queue = use_memory_services(monkeypatch)
    owner = new_account("incarca-4@test.invalid")
    reader = new_account("cititor-incarca-4@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Documente 4")
    add_member(client, owner, kb_id, reader, "reader")
    response = upload(reader, kb_id, b"%PDF-1.7 documentul patru")
    assert response.status_code == 403
    assert count_documents(kb_id) == 0
    assert store.files == {}


def test_cine_nu_e_membru_nu_poate_incarca(monkeypatch):
    store, _queue = use_memory_services(monkeypatch)
    owner = new_account("incarca-5@test.invalid")
    stranger = new_account("strain-incarca-5@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Documente 5")
    response = upload(stranger, kb_id, b"%PDF-1.7 documentul cinci")
    assert response.status_code == 404
    assert count_documents(kb_id) == 0
    assert store.files == {}


def test_un_fisier_care_nu_e_pdf_este_refuzat(monkeypatch):
    store, _queue = use_memory_services(monkeypatch)
    owner = new_account("incarca-6@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Documente 6")
    response = upload(owner, kb_id, b"MZ un program, nu un document")
    assert response.status_code == 415
    assert count_documents(kb_id) == 0
    assert store.files == {}


def test_acelasi_fisier_este_refuzat_a_doua_oara_doar_in_aceeasi_baza(monkeypatch):
    store, _queue = use_memory_services(monkeypatch)
    owner = new_account("incarca-7@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Documente 7")
    other_kb_id = new_knowledge_base(client, owner, "Documente 7 bis")
    content = b"%PDF-1.7 documentul sapte"
    upload(owner, kb_id, content)
    assert upload(owner, kb_id, content).status_code == 409
    assert count_documents(kb_id) == 1
    # În altă bază de cunoștințe, același fișier e primit.
    assert upload(owner, other_kb_id, content).status_code == 201
    assert len(store.files) == 2


def test_peste_limita_de_spatiu_fisierul_este_refuzat(monkeypatch):
    store, _queue = use_memory_services(monkeypatch)
    owner = new_account("incarca-8@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Documente 8")
    first = b"%PDF-1.7 primul document"
    second = b"%PDF-1.7 al doilea document"
    # Limita lasă loc primului fișier, dar nu și celui de-al doilea.
    set_storage_limit(owner["id"], len(first) + len(second) - 1)
    assert upload(owner, kb_id, first).status_code == 201
    assert upload(owner, kb_id, second).status_code == 413
    assert count_documents(kb_id) == 1
    assert len(store.files) == 1


def test_daca_mesajul_nu_pleaca_nu_ramane_nimic_in_urma(monkeypatch):
    store, _queue = use_memory_services(monkeypatch)

    # În locul cozii: o funcție care dă eroare, ca atunci când RabbitMQ e oprit.
    def no_queue():
        raise ConnectionError("RabbitMQ nu răspunde.")

    monkeypatch.setattr(documents, "open_queue", no_queue)
    owner = new_account("incarca-9@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Documente 9")
    response = upload(owner, kb_id, b"%PDF-1.7 documentul noua")
    assert response.status_code == 503
    assert count_documents(kb_id) == 0
    assert find_versions(kb_id) == []
    assert store.files == {}


def test_un_cititor_vede_documentul_si_starea_lui(monkeypatch):
    use_memory_services(monkeypatch)
    owner = new_account("citeste-1@test.invalid")
    reader = new_account("citeste-2@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Documente 10")
    add_member(client, owner, kb_id, reader, "reader")
    content = b"%PDF-1.7 documentul zece"
    uploaded = upload(owner, kb_id, content).json()
    response = client.get(
        f"/api/documents/{uploaded['document_id']}", headers=reader["headers"]
    )
    assert response.status_code == 200
    document = response.json()
    assert document["kb_id"] == kb_id
    assert document["title"] == "ghid.pdf"
    version = document["versions"][0]
    assert version["id"] == uploaded["version_id"]
    assert version["status"] == "uploaded"
    assert version["size_bytes"] == len(content)
    # Calea din stocare și amprenta nu ies din baza de date.
    stored = find_versions(kb_id)[0]
    assert stored.blob_path not in response.text
    assert stored.sha256 not in response.text


def test_un_strain_primeste_acelasi_raspuns_ca_la_un_document_inexistent(monkeypatch):
    use_memory_services(monkeypatch)
    owner = new_account("citeste-3@test.invalid")
    stranger = new_account("citeste-4@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Documente 11")
    uploaded = upload(owner, kb_id, b"%PDF-1.7 documentul unsprezece").json()
    refused = client.get(
        f"/api/documents/{uploaded['document_id']}", headers=stranger["headers"]
    )
    missing = client.get(f"/api/documents/{uuid.uuid4()}", headers=stranger["headers"])
    assert refused.status_code == 404
    assert missing.status_code == 404
    # Din răspuns nu se poate afla care dintre cele două documente există.
    assert refused.json() == missing.json()


def retry(account: dict, version_id: str):
    """Cere reluarea prelucrării versiunii date, în numele contului dat."""
    return client.post(f"/api/versions/{version_id}/retry", headers=account["headers"])


def test_o_indexare_esuata_e_reluata_fara_scoaterea_textului(monkeypatch):
    _store, queue = use_memory_services(monkeypatch)
    owner = new_account("reia-1@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Reluare 1")
    version_id = upload(owner, kb_id, b"%PDF-1.7 reluare unu").json()["version_id"]
    # Mesajul urcării e scos din coadă, ca să rămână doar cel al reluării.
    queue.receive("ingest")
    fail_indexing(version_id)
    response = retry(owner, version_id)
    assert response.status_code == 200
    assert response.json()["status"] == "ocr_done"
    assert find_versions(kb_id)[0].status == "ocr_done"
    # Jobul index are din nou toate încercările; jobul ocr rămâne încheiat.
    assert tuple(find_job(version_id, "index")) == ("queued", 0, None)
    assert find_job(version_id, "ocr").status == "done"
    assert queue.receive("ingest").content == {"version_id": version_id}


def test_o_versiune_care_nu_a_esuat_nu_e_reluata(monkeypatch):
    _store, queue = use_memory_services(monkeypatch)
    owner = new_account("reia-2@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Reluare 2")
    version_id = upload(owner, kb_id, b"%PDF-1.7 reluare doi").json()["version_id"]
    queue.receive("ingest")
    assert retry(owner, version_id).status_code == 409
    assert find_versions(kb_id)[0].status == "uploaded"
    assert queue.receive("ingest") is None


def test_un_cititor_nu_poate_relua_prelucrarea(monkeypatch):
    use_memory_services(monkeypatch)
    owner = new_account("reia-3@test.invalid")
    reader = new_account("cititor-reia-3@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Reluare 3")
    add_member(client, owner, kb_id, reader, "reader")
    version_id = upload(owner, kb_id, b"%PDF-1.7 reluare trei").json()["version_id"]
    fail_indexing(version_id)
    assert retry(reader, version_id).status_code == 403
    assert find_versions(kb_id)[0].status == "failed"


def test_lista_documentelor_arata_ultima_versiune_tuturor_membrilor(monkeypatch):
    use_memory_services(monkeypatch)
    owner = new_account("lista-doc-1@test.invalid")
    reader = new_account("lista-doc-2@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Documente lista")
    add_member(client, owner, kb_id, reader, "reader")
    first = upload(owner, kb_id, b"%PDF-1.7 primul").json()
    second = upload(owner, kb_id, b"%PDF-1.7 al doilea").json()
    response = client.get(
        f"/api/knowledge-bases/{kb_id}/documents", headers=reader["headers"]
    )
    assert response.status_code == 200
    documents = response.json()["documents"]
    # Cel mai nou document e primul.
    assert [d["id"] for d in documents] == [
        second["document_id"],
        first["document_id"],
    ]
    assert documents[0]["version"]["id"] == second["version_id"]
    assert documents[0]["version"]["status"] == "uploaded"


def test_un_strain_nu_vede_lista_documentelor(monkeypatch):
    use_memory_services(monkeypatch)
    owner = new_account("lista-doc-3@test.invalid")
    stranger = new_account("lista-doc-4@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Documente lista 2")
    upload(owner, kb_id, b"%PDF-1.7 ascuns")
    response = client.get(
        f"/api/knowledge-bases/{kb_id}/documents", headers=stranger["headers"]
    )
    assert response.status_code == 404


def test_spatiul_folosit_numara_fisierele_contului(monkeypatch):
    use_memory_services(monkeypatch)
    owner = new_account("spatiu-1@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Documente spatiu")
    content = b"%PDF-1.7 zece octeti"
    upload(owner, kb_id, content)
    response = client.get("/api/storage", headers=owner["headers"])
    assert response.status_code == 200
    assert response.json()["used_bytes"] == len(content)


def test_un_cititor_descarca_fisierul_original(monkeypatch):
    use_memory_services(monkeypatch)
    owner = new_account("descarca-1@test.invalid")
    reader = new_account("descarca-2@test.invalid")
    stranger = new_account("descarca-3@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Documente descarcare")
    add_member(client, owner, kb_id, reader, "reader")
    content = b"%PDF-1.7 originalul"
    document_id = upload(owner, kb_id, content).json()["document_id"]
    response = client.get(
        f"/api/documents/{document_id}/file", headers=reader["headers"]
    )
    assert response.status_code == 200
    assert response.content == content
    assert response.headers["content-disposition"].startswith("attachment;")
    response = client.get(
        f"/api/documents/{document_id}/file", headers=stranger["headers"]
    )
    assert response.status_code == 404


def test_proprietarul_sterge_documentul_si_fisierul(monkeypatch):
    store, _ = use_memory_services(monkeypatch)
    owner = new_account("sterge-1@test.invalid")
    editor = new_account("sterge-2@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Documente stergere")
    add_member(client, owner, kb_id, editor, "editor")
    document_id = upload(owner, kb_id, b"%PDF-1.7 de sters").json()["document_id"]
    response = client.delete(f"/api/documents/{document_id}", headers=editor["headers"])
    assert response.status_code == 403
    response = client.delete(f"/api/documents/{document_id}", headers=owner["headers"])
    assert response.status_code == 204
    assert count_documents(kb_id) == 0
    assert store.files == {}


def test_proprietarul_aproba_un_document_din_carantina(monkeypatch):
    _store, queue = use_memory_services(monkeypatch)
    owner = new_account("carantina-1@test.invalid")
    editor = new_account("carantina-2@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Carantina 1")
    add_member(client, owner, kb_id, editor, "editor")
    uploaded = upload(owner, kb_id, b"%PDF-1.7 carantina unu").json()
    document_id, version_id = uploaded["document_id"], uploaded["version_id"]
    queue.receive("ingest")
    quarantine(version_id)
    # Proprietarul vede în listă pagina suspectă și motivul.
    listed = client.get(
        f"/api/knowledge-bases/{kb_id}/documents", headers=owner["headers"]
    ).json()["documents"][0]["version"]
    assert listed["status"] == "quarantined"
    assert listed["flagged_pages"] == [{"page_no": 1, "reasons": ["white_text"]}]
    approve = f"/api/documents/{document_id}/approve"
    assert client.post(approve, headers=editor["headers"]).status_code == 403
    response = client.post(approve, headers=owner["headers"])
    assert response.status_code == 200
    # Workerul primește versiunea gata de indexare.
    assert find_versions(kb_id)[0].status == "ocr_done"
    assert queue.receive("ingest").content == {"version_id": version_id}
    # A doua aprobare nu mai găsește documentul în carantină.
    assert client.post(approve, headers=owner["headers"]).status_code == 409


def test_proprietarul_respinge_un_document_din_carantina(monkeypatch):
    store, _ = use_memory_services(monkeypatch)
    owner = new_account("carantina-3@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Carantina 2")
    uploaded = upload(owner, kb_id, b"%PDF-1.7 carantina doi").json()
    reject = f"/api/documents/{uploaded['document_id']}/reject"
    # Un document care nu e în carantină nu poate fi respins.
    assert client.post(reject, headers=owner["headers"]).status_code == 409
    quarantine(uploaded["version_id"])
    response = client.post(reject, headers=owner["headers"])
    assert response.status_code == 204
    assert count_documents(kb_id) == 0
    assert store.files == {}
