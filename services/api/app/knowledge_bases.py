"""Rutele pentru bazele de cunoștințe.

O bază de cunoștințe e un grup de documente în care se pot pune întrebări.
Membrii ei și rolul fiecăruia (owner, editor, reader) stau în tabela
kb_members. Un administrator (users.is_admin) poate face în orice bază tot
ce poate face proprietarul ei.
"""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Connection, Row, text

from app.auth import current_user
from common.database import get_engine

# Grupul rutelor din acest fișier; app/main.py îl adaugă la aplicație.
router = APIRouter()


class CreateKnowledgeBaseRequest(BaseModel):
    """Datele trimise la crearea unei baze de cunoștințe."""

    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)


# status_code=201: codul HTTP „Created", pentru o cerere care a creat ceva.
@router.post("/api/knowledge-bases", status_code=201)
def create_knowledge_base(
    body: CreateKnowledgeBaseRequest, user: Row = Depends(current_user)
):
    """Creează o bază de cunoștințe; cine o creează devine owner al ei."""
    # Cele două inserări sunt în aceeași tranzacție: dacă a doua eșuează,
    # nu rămâne o bază de cunoștințe fără niciun membru.
    with get_engine().begin() as connection:
        # Proprietarul e contul din tokenul de acces, nu o valoare din cerere.
        knowledge_base = connection.execute(
            text(
                "INSERT INTO knowledge_bases (name, description, owner_id) "
                "VALUES (:name, :description, :owner_id) RETURNING id"
            ),
            {
                "name": body.name,
                "description": body.description,
                "owner_id": user.id,
            },
        ).fetchone()
        connection.execute(
            text(
                "INSERT INTO kb_members (kb_id, user_id, role) "
                "VALUES (:kb_id, :user_id, 'owner')"
            ),
            {"kb_id": knowledge_base.id, "user_id": user.id},
        )
    return {"id": str(knowledge_base.id), "name": body.name}


def check_role(
    connection: Connection,
    kb_id: uuid.UUID,
    user: Row,
    allowed_roles: set[str],
    refusal: str,
) -> Row:
    """Verifică dacă contul are, în baza de cunoștințe, unul dintre rolurile admise.

    Administratorii trec fără să fie membri. Refuză cu 404 dacă baza nu
    există sau contul nu e membru și cu 403, cu mesajul din refusal, dacă
    rolul lui nu e printre cele admise. Întoarce rândul bazei de cunoștințe.

    Lucrează pe conexiunea primită, ca verificarea să facă parte din aceeași
    tranzacție cu ce urmează în rută.
    """
    knowledge_base = connection.execute(
        text("SELECT id, owner_id FROM knowledge_bases WHERE id = :id"),
        {"id": kb_id},
    ).fetchone()
    if knowledge_base is None:
        raise HTTPException(404, "Baza de cunoștințe nu există.")
    if not user.is_admin:
        membership = connection.execute(
            text(
                "SELECT role FROM kb_members "
                "WHERE kb_id = :kb_id AND user_id = :user_id"
            ),
            {"kb_id": kb_id, "user_id": user.id},
        ).fetchone()
        # Cine nu e membru primește același răspuns ca pentru o bază
        # inexistentă, ca să nu poată afla că baza există.
        if membership is None:
            raise HTTPException(404, "Baza de cunoștințe nu există.")
        if membership.role not in allowed_roles:
            raise HTTPException(403, refusal)
    return knowledge_base


class AddMemberRequest(BaseModel):
    """Datele trimise la adăugarea unui membru."""

    # Identificatorul contului adăugat; omul îl vede la /api/auth/me.
    user_id: uuid.UUID
    # Literal: exact una dintre valorile enumerate. Rolul owner nu se poate da.
    role: Literal["editor", "reader"]


# {kb_id} din cale ajunge în parametrul cu același nume al funcției.
@router.post("/api/knowledge-bases/{kb_id}/members")
def add_member(
    kb_id: uuid.UUID, body: AddMemberRequest, user: Row = Depends(current_user)
):
    """Adaugă un membru într-o bază de cunoștințe sau îi schimbă rolul.

    Au voie proprietarul bazei și administratorii.
    """
    with get_engine().begin() as connection:
        knowledge_base = check_role(
            connection,
            kb_id,
            user,
            {"owner"},
            "Doar proprietarul poate adăuga membri.",
        )
        # Fără această regulă, baza ar putea rămâne fără proprietar.
        if body.user_id == knowledge_base.owner_id:
            raise HTTPException(400, "Rolul proprietarului nu se poate schimba.")
        account = connection.execute(
            text("SELECT 1 FROM users WHERE id = :id"), {"id": body.user_id}
        ).fetchone()
        if account is None:
            raise HTTPException(404, "Nu există cont cu acest id.")
        # Dacă omul e deja membru, ON CONFLICT îi schimbă rolul; EXCLUDED e
        # rândul care nu a putut fi inserat.
        connection.execute(
            text(
                "INSERT INTO kb_members (kb_id, user_id, role) "
                "VALUES (:kb_id, :user_id, :role) "
                "ON CONFLICT (kb_id, user_id) DO UPDATE SET role = EXCLUDED.role"
            ),
            {"kb_id": kb_id, "user_id": body.user_id, "role": body.role},
        )
    return {"kb_id": str(kb_id), "user_id": str(body.user_id), "role": body.role}
