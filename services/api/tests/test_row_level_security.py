"""Row-Level Security: a doua barieră, în PostgreSQL, după verificarea rolului.

Interogările de aici nu filtrează după baza de cunoștințe, ca o rută care ar
uita filtrul. Rândurile străine trebuie să lipsească totuși din rezultat.
"""

from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.access import user_transaction
from common.database import get_engine
from tests.helpers import (
    add_chunk,
    admin_headers,
    find_user,
    new_account,
    new_client,
    new_knowledge_base,
    unit_vector,
)

client = new_client()

# Fără WHERE: numără tot ce lasă PostgreSQL să se vadă.
COUNT_ALL = text(
    "SELECT (SELECT count(*) FROM chunks WHERE kb_id = :kb_id) AS chunks, "
    "(SELECT count(*) FROM documents WHERE kb_id = :kb_id) AS documents"
)


def count_visible(user, kb_id: str):
    with user_transaction(user) as connection:
        return connection.execute(COUNT_ALL, {"kb_id": kb_id}).fetchone()


def test_un_strain_nu_vede_randurile_bazei_nici_fara_filtru():
    owner = new_account("rls-1@test.invalid")
    new_account("rls-2@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Baza RLS 1")
    add_chunk(kb_id, owner["id"], "text ascuns", unit_vector(0), unit_vector(0))
    assert tuple(count_visible(find_user("rls-1@test.invalid"), kb_id)) == (1, 1)
    assert tuple(count_visible(find_user("rls-2@test.invalid"), kb_id)) == (0, 0)


def test_fara_cont_in_tranzactie_nu_se_vede_nimic():
    owner = new_account("rls-3@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Baza RLS 2")
    add_chunk(kb_id, owner["id"], "text ascuns", unit_vector(0), unit_vector(0))
    with get_engine().begin() as connection:
        assert tuple(connection.execute(COUNT_ALL, {"kb_id": kb_id}).fetchone()) == (
            0,
            0,
        )


def test_administratorul_vede_baza_fara_sa_fie_membru():
    owner = new_account("rls-4@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Baza RLS 3")
    add_chunk(kb_id, owner["id"], "text", unit_vector(0), unit_vector(0))
    admin_id = client.get("/api/auth/me", headers=admin_headers()).json()["id"]
    # user_transaction folosește doar id-ul contului.
    with user_transaction(SimpleNamespace(id=admin_id)) as connection:
        assert tuple(connection.execute(COUNT_ALL, {"kb_id": kb_id}).fetchone()) == (
            1,
            1,
        )


def test_un_strain_nu_poate_scrie_in_baza():
    owner = new_account("rls-5@test.invalid")
    new_account("rls-6@test.invalid")
    kb_id = new_knowledge_base(client, owner, "Baza RLS 4")
    stranger = find_user("rls-6@test.invalid")
    with (
        pytest.raises(DBAPIError, match="row-level security"),
        user_transaction(stranger) as connection,
    ):
        connection.execute(
            text("INSERT INTO documents (kb_id, title) VALUES (:kb_id, 'strecurat')"),
            {"kb_id": kb_id},
        )
