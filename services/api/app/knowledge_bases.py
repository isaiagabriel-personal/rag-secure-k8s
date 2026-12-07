"""Rutele pentru bazele de cunoștințe.

O bază de cunoștințe e un grup de documente în care se pot pune întrebări.
Membrii ei și rolul fiecăruia (owner, editor, reader) stau în tabela
kb_members.
"""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import Row, text

from app.auth import current_user
from app.db import get_engine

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
