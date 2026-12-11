"""Testele evidenței de prelucrare (app/jobs.py).

Verifică regulile după care start_job hotărăște dacă prelucrarea unei
versiuni poate începe: fiecare încercare e numărată, peste limită versiunea e
marcată eșuată, iar un job încheiat nu mai e atins; și că finish_ocr, chemat
din nou pentru aceeași versiune, înlocuiește paginile în loc să le dubleze.

Au nevoie de o bază de date PostgreSQL cu migrările aplicate. Se rulează cu:
scripts/test-worker.sh
"""

from sqlalchemy import text

from app.jobs import MAX_ATTEMPTS, TOO_MANY_ATTEMPTS, finish_ocr, start_job
from app.pdf_text import Page
from tests.helpers import admin_engine, new_version, read_pages_text, read_state


def test_prima_incercare_e_numarata():
    version_id = new_version()

    can_start = start_job(version_id, "ocr")

    assert can_start is True
    state = read_state(version_id, "ocr")
    assert state.version_status == "ocr_running"
    assert state.job_status == "running"
    assert state.attempts == 1


def test_peste_limita_de_incercari_versiunea_e_marcata_esuata():
    version_id = new_version()
    # Încercările permise: fiecare livrare a mesajului pornește prelucrarea.
    for _ in range(MAX_ATTEMPTS):
        assert start_job(version_id, "ocr") is True

    # Încă o livrare, după ce limita a fost atinsă.
    can_start = start_job(version_id, "ocr")

    assert can_start is False
    state = read_state(version_id, "ocr")
    assert state.version_status == "failed"
    assert state.job_status == "failed"
    assert state.last_error == TOO_MANY_ATTEMPTS


def test_un_job_incheiat_nu_e_atins():
    version_id = new_version()
    # Jobul e trecut „done" de administrator, ca după o prelucrare reușită al
    # cărei mesaj mai e livrat o dată.
    with admin_engine().begin() as connection:
        connection.execute(
            text("UPDATE jobs SET status = 'done' WHERE version_id = :id"),
            {"id": version_id},
        )

    can_start = start_job(version_id, "ocr")

    assert can_start is False
    state = read_state(version_id, "ocr")
    assert state.job_status == "done"
    assert state.attempts == 0
    assert state.version_status == "uploaded"


def test_paginile_unei_prelucrari_reluate_le_inlocuiesc_pe_cele_vechi():
    version_id = new_version()
    # Prima scriere, ca la o încercare ale cărei pagini au rămas în bază.
    # Al doilea și al treilea argument al lui Page sunt lista motivelor și
    # lista titlurilor, aici goale.
    old_pages = [
        Page("veche 1", [], []),
        Page("veche 2", [], []),
        Page("veche 3", [], []),
    ]
    finish_ocr(version_id, old_pages)

    finish_ocr(version_id, [Page("nouă 1", [], []), Page("nouă 2", [], [])])

    assert read_pages_text(version_id) == ["nouă 1", "nouă 2"]
    assert read_state(version_id, "ocr").pages_count == 2
