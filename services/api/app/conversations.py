"""Rutele conversațiilor: întrebarea către asistent și istoricul ei.

POST /api/ask                    răspunde la o întrebare și salvează schimbul
GET  /api/conversations          conversațiile contului, cea mai recentă prima
GET  /api/conversations/{id}     schimburile unei conversații, în ordine

O conversație e doar a contului care a creat-o: nici administratorii nu le văd
pe ale altora. Un schimb (întrebare + răspuns) e un rând în tabela messages.

Modelul poate scrie zeci de secunde, deci cererea nu ține o conexiune la bază
cât timp așteaptă: verificarea, fiecare căutare și salvarea au fiecare
tranzacția lor scurtă.

Răspunsul la /api/ask vine prin Server-Sent Events (SSE): o singură cerere
HTTP, la care serverul trimite evenimente pe rând, pe măsură ce apar. Fiecare
eveniment are un nume și date JSON:

    event: status   {"text": "caut în documente"}     pasul în care e cererea
    event: text     {"text": "..."}                    răspunsul
    event: done     {"conversation_id", "message_id", "sources"}
    event: error    {"detail": "..."}                  modelul nu a răspuns

Verificarea bazelor și a conversației se face înainte de primul eveniment,
deci un refuz vine ca răspuns obișnuit, cu codul 404.
"""

import json
import logging
import os
import uuid
from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import Connection, Row, text

from app import ask
from app.access import user_transaction
from app.auth import current_user
from app.knowledge_bases import check_role
from app.search import search

router = APIRouter()
log = logging.getLogger(__name__)

# Câte schimburi anterioare ale conversației primește modelul.
HISTORY_EXCHANGES = 3
# Câte caractere din prima întrebare devin titlul conversației.
TITLE_LENGTH = 80

CONVERSATION_NOT_FOUND = "Conversația nu există."


class AskRequest(BaseModel):
    """Datele trimise cu o întrebare."""

    question: str = Field(min_length=1, max_length=1000)
    # Bazele de cunoștințe în care are voie să caute: cel puțin una, cel mult 10.
    kb_ids: list[uuid.UUID] = Field(min_length=1, max_length=10)
    # Lipsește la prima întrebare: atunci se creează o conversație nouă.
    conversation_id: uuid.UUID | None = None


def find_conversation(
    connection: Connection, conversation_id: uuid.UUID, user: Row
) -> Row:
    """Întoarce conversația, dacă e a contului; altfel refuză cu 404.

    O conversație străină primește același răspuns ca una inexistentă, ca să
    nu se poată afla că există.
    """
    conversation = connection.execute(
        text(
            "SELECT id, title, created_at, updated_at FROM conversations "
            "WHERE id = :id AND user_id = :user_id"
        ),
        {"id": conversation_id, "user_id": user.id},
    ).fetchone()
    if conversation is None:
        raise HTTPException(404, CONVERSATION_NOT_FOUND)
    return conversation


def cited_only(sources: list[dict]) -> list[dict]:
    """Întoarce sursele citate în răspuns, fără câmpul cited."""
    return [
        {key: value for key, value in source.items() if key != "cited"}
        for source in sources
        if source["cited"]
    ]


@router.post("/api/ask")
def ask_route(body: AskRequest, user: Row = Depends(current_user)):
    """Răspunde la o întrebare din bazele date, prin SSE, și salvează schimbul.

    Au voie membrii bazelor, cu orice rol, și administratorii.
    """
    with user_transaction(user) as connection:
        for kb_id in body.kb_ids:
            # Toate rolurile sunt admise, deci check_role refuză doar, cu 404,
            # o bază care nu există sau la care contul nu e membru.
            check_role(connection, kb_id, user, {"owner", "editor", "reader"}, "")
        history = []
        if body.conversation_id is not None:
            find_conversation(connection, body.conversation_id, user)
            rows = connection.execute(
                text(
                    "SELECT question, answer FROM messages "
                    "WHERE conversation_id = :id "
                    "ORDER BY created_at DESC LIMIT :limit"
                ),
                {"id": body.conversation_id, "limit": HISTORY_EXCHANGES},
            ).fetchall()
            # Cel mai vechi schimb primul, cum le citește modelul.
            history = [(row.question, row.answer) for row in reversed(rows)]

    def find(query: str) -> list[dict]:
        """Caută interogarea modelului doar în bazele din cerere."""
        with user_transaction(user) as connection:
            return search(connection, query, body.kb_ids)

    def events() -> Iterator[str]:
        """Trimite evenimentele răspunsului și, la final, salvează schimbul."""
        try:
            for kind, content in ask.answer(body.question, history, find):
                if kind == "done":
                    done = content
                else:
                    yield sse(kind, {"text": content})
        # OSError cuprinde conexiunea refuzată și timpul de răspuns depășit, la
        # model sau la serviciul embed. Codul HTTP a plecat deja, cu primul
        # eveniment, deci eroarea vine ca eveniment.
        except OSError:
            log.exception("Modelul sau serviciul embed nu au răspuns.")
            yield sse("error", {"detail": "Asistentul nu e disponibil acum."})
            return
        conversation_id, message_id = save(body, user, done)
        yield sse(
            "done",
            {
                "conversation_id": str(conversation_id),
                "message_id": str(message_id),
                "sources": done["sources"],
            },
        )

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        # Cache-Control: no-cache cere ca răspunsul să nu fie păstrat de
        # nimeni pe drum, fiecare întrebare fiind alta.
        headers={"Cache-Control": "no-cache"},
    )


def sse(kind: str, data: dict) -> str:
    """Scrie un eveniment SSE: numele, datele JSON și un rând gol la final.

    ensure_ascii=False lasă diacriticele ca atare, nu ca \\u021b.
    """
    return f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def save(body: AskRequest, user: Row, done: dict) -> tuple[uuid.UUID, uuid.UUID]:
    """Salvează schimbul; întoarce id-ul conversației și pe al mesajului.

    La prima întrebare creează conversația, cu începutul întrebării ca titlu.
    """
    cited = {source["n"] for source in done["sources"]}
    # Se păstrează toate fragmentele trimise modelului, cu semnul celor citate.
    sources = [{**source, "cited": source["n"] in cited} for source in done["sent"]]
    with user_transaction(user) as connection:
        if body.conversation_id is None:
            conversation_id = connection.execute(
                text(
                    "INSERT INTO conversations (user_id, title) "
                    "VALUES (:user_id, :title) RETURNING id"
                ),
                {"user_id": user.id, "title": body.question[:TITLE_LENGTH]},
            ).scalar()
        else:
            conversation_id = body.conversation_id
            connection.execute(
                text("UPDATE conversations SET updated_at = now() WHERE id = :id"),
                {"id": conversation_id},
            )
        message_id = connection.execute(
            text(
                "INSERT INTO messages (conversation_id, kb_ids, question, answer, "
                "queries, sources, retried, fallback, model, latency_ms) "
                "VALUES (:conversation_id, :kb_ids, :question, :answer, :queries, "
                "CAST(:sources AS jsonb), :retried, :fallback, :model, :latency_ms) "
                "RETURNING id"
            ),
            {
                "conversation_id": conversation_id,
                "kb_ids": body.kb_ids,
                "question": body.question,
                "answer": done["answer"],
                "queries": done["queries"],
                "sources": json.dumps(sources),
                "retried": done["retried"],
                "fallback": done["fallback"],
                "model": os.environ["LLM_MODEL"],
                "latency_ms": done["latency_ms"],
            },
        ).scalar()
    return conversation_id, message_id


@router.get("/api/conversations")
def list_conversations(user: Row = Depends(current_user)):
    """Conversațiile contului, cea cu ultima întrebare cea mai recentă prima."""
    with user_transaction(user) as connection:
        rows = connection.execute(
            text(
                "SELECT id, title, updated_at FROM conversations "
                "WHERE user_id = :user_id ORDER BY updated_at DESC"
            ),
            {"user_id": user.id},
        ).fetchall()
    return {
        "conversations": [
            {"id": str(row.id), "title": row.title, "updated_at": row.updated_at}
            for row in rows
        ]
    }


@router.get("/api/conversations/{conversation_id}")
def read_conversation(conversation_id: uuid.UUID, user: Row = Depends(current_user)):
    """Schimburile unei conversații a contului, cel mai vechi primul."""
    with user_transaction(user) as connection:
        conversation = find_conversation(connection, conversation_id, user)
        rows = connection.execute(
            text(
                "SELECT id, kb_ids, question, answer, sources, created_at FROM messages "
                "WHERE conversation_id = :id ORDER BY created_at"
            ),
            {"id": conversation_id},
        ).fetchall()
    return {
        "id": str(conversation.id),
        "title": conversation.title,
        "messages": [
            {
                "id": str(row.id),
                # Bazele în care s-a căutat, ca interfața să le aleagă din nou
                # când conversația e redeschisă.
                "kb_ids": [str(kb_id) for kb_id in row.kb_ids],
                "question": row.question,
                "answer": row.answer,
                # psycopg transformă coloana jsonb înapoi în listă de dicționare.
                "sources": cited_only(row.sources),
                "created_at": row.created_at,
            }
            for row in rows
        ],
    }
