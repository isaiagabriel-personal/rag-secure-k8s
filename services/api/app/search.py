"""Căutarea fragmentelor potrivite unei întrebări, în bazele de cunoștințe date.

Trei liste de candidați, fiecare cu cel mult CANDIDATES fragmente:

    cuvinte     fragmentele care conțin cuvintele întrebării, fără diacritice
    titluri     fragmentele al căror titlu e cel mai apropiat ca înțeles
    fragmente   fragmentele al căror titlu + text e cel mai apropiat ca înțeles

Listele se unesc cu Reciprocal Rank Fusion (RRF; Cormack, Clarke și Büttcher,
2009): fiecare fragment primește suma lui 1 / (RRF_K + locul) din fiecare
listă în care apare. Contează doar locul, nu scorul fiecărei liste, deci un
fragment găsit în mai multe liste urcă peste unul găsit într-una singură.
"""

import re
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Connection, Row, text

from app.access import user_transaction
from app.auth import current_user
from app.knowledge_bases import check_role
from app.stop_words import STOP_WORDS, without_accents
from common.embed import embed
from common.normalize import normalize

router = APIRouter()

# Câte fragmente aduce fiecare listă înainte de unire.
CANDIDATES = 50
# Constanta din formula RRF, valoarea din articolul original. Una mai mare
# micșorează diferența dintre primele locuri și cele de mai jos.
RRF_K = 60
# Câte fragmente întoarce căutarea.
TOP_K = 8

# Partea comună a celor trei liste: doar fragmentele bazelor cerute, din
# versiunile gata de căutare.
FROM_READY_CHUNKS = (
    "FROM chunks JOIN document_versions ON document_versions.id = chunks.version_id "
    "WHERE chunks.kb_id = ANY(:kb_ids) AND document_versions.status = 'ready' "
)

# Cuvintele: to_tsquery primește cuvintele întrebării legate cu „sau" (|);
# romanian_unaccent le scoate diacriticele și le reduce la rădăcină, la fel
# ca la indexare. ts_rank_cd dă mai mult fragmentelor care conțin mai multe
# dintre cuvinte, mai des și mai aproape unele de altele.
KEYWORDS = text(
    "SELECT chunks.id "
    + FROM_READY_CHUNKS
    + "AND chunks.tsv @@ to_tsquery('romanian_unaccent', :terms) "
    "ORDER BY ts_rank_cd(chunks.tsv, to_tsquery('romanian_unaccent', :terms)) "
    "DESC LIMIT :limit"
)
# <=> e distanța cosinus din pgvector: cu cât e mai mică, cu atât textele sunt
# mai apropiate ca înțeles.
TITLES = text(
    "SELECT chunks.id "
    + FROM_READY_CHUNKS
    + "ORDER BY chunks.title_embedding <=> CAST(:vector AS vector) LIMIT :limit"
)
CHUNKS = text(
    "SELECT chunks.id "
    + FROM_READY_CHUNKS
    + "ORDER BY chunks.embedding <=> CAST(:vector AS vector) LIMIT :limit"
)


def keyword_terms(question: str) -> str:
    """Întoarce cuvintele întrebării, fără cele de legătură, legate cu „ | ".

    „Doza de bisoprolol la pacienții cu IC?" → „doza | bisoprolol | pacienții | ic".
    """
    # \w+ ia doar literele și cifrele, deci semnele cu înțeles special pentru
    # to_tsquery (&, |, !, paranteze) nu ajung în căutare.
    words = re.findall(r"\w+", question.lower())
    return " | ".join(word for word in words if without_accents(word) not in STOP_WORDS)


def search(
    connection: Connection, question: str, kb_ids: list[uuid.UUID]
) -> list[dict]:
    """Întoarce cele mai potrivite TOP_K fragmente, cel mai potrivit primul.

    Nu verifică dreptul de acces la bazele date: îl verifică cine cheamă.
    """
    # Întrebarea e curățată la fel ca textul paginilor (ş → ș, ligaturi), ca
    # să se potrivească cu ce e în bază.
    question = normalize(question)
    # Vectorul pleacă spre bază ca text, „[0.01, -0.2, ...]", ca la indexare.
    vector = str(embed([question])[0])
    # Indexul de vectori găsește întâi vecinii apropiați, apoi aplică filtrul
    # pe bazele de cunoștințe; cu setarea aceasta caută mai departe până
    # strânge destui care trec filtrul. LOCAL: doar în tranzacția curentă.
    connection.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
    params = {
        "kb_ids": kb_ids,
        "terms": keyword_terms(question),
        "vector": vector,
        "limit": CANDIDATES,
    }

    scores = {}
    for query in (KEYWORDS, TITLES, CHUNKS):
        chunk_ids = connection.execute(query, params).scalars().all()
        # enumerate numără locurile de la 1: primul fragment are locul 1.
        for place, chunk_id in enumerate(chunk_ids, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0) + 1 / (RRF_K + place)
    best = sorted(scores, key=scores.get, reverse=True)[:TOP_K]

    rows = connection.execute(
        text(
            "SELECT chunks.id, chunks.page_no, chunks.title, chunks.text, "
            "documents.id AS document_id, documents.title AS document_title "
            "FROM chunks "
            "JOIN document_versions ON document_versions.id = chunks.version_id "
            "JOIN documents ON documents.id = document_versions.document_id "
            "WHERE chunks.id = ANY(:ids)"
        ),
        {"ids": best},
    ).fetchall()
    # Baza întoarce rândurile în altă ordine; se pun înapoi în ordinea scorului.
    by_id = {row.id: row for row in rows}
    return [
        {
            "chunk_id": str(chunk_id),
            "document_id": str(by_id[chunk_id].document_id),
            "document_title": by_id[chunk_id].document_title,
            "page_no": by_id[chunk_id].page_no,
            "title": by_id[chunk_id].title,
            "text": by_id[chunk_id].text,
            "score": round(scores[chunk_id], 4),
        }
        for chunk_id in best
    ]


class SearchRequest(BaseModel):
    """Datele trimise la o căutare."""

    question: str = Field(min_length=1, max_length=1000)
    # Bazele de cunoștințe în care se caută: cel puțin una, cel mult 10.
    kb_ids: list[uuid.UUID] = Field(min_length=1, max_length=10)


@router.post("/api/search")
def search_route(body: SearchRequest, user: Row = Depends(current_user)):
    """Caută în bazele date; au voie membrii lor, cu orice rol, și administratorii."""
    with user_transaction(user) as connection:
        for kb_id in body.kb_ids:
            # Toate rolurile sunt admise, deci check_role refuză doar, cu 404,
            # o bază care nu există sau la care contul nu e membru.
            check_role(connection, kb_id, user, {"owner", "editor", "reader"}, "")
        try:
            results = search(connection, body.question, body.kb_ids)
        # OSError cuprinde conexiunea refuzată și timpul de răspuns depășit.
        except OSError as error:
            raise HTTPException(503, "Căutarea nu e disponibilă acum.") from error
    return {"results": results}


@router.get("/api/chunks/{chunk_id}")
def read_chunk(chunk_id: uuid.UUID, user: Row = Depends(current_user)):
    """Textul unui fragment, pentru panoul de surse din interfață.

    Accesul se verifică la fiecare cerere: cine a fost scos din bază nu mai
    citește fragmentele ei, nici din conversațiile vechi. Ca la căutare, se
    văd doar fragmentele versiunilor gata de căutare, nu și cele din carantină.
    """
    with user_transaction(user) as connection:
        chunk = connection.execute(
            text(
                "SELECT chunks.id, chunks.kb_id, chunks.page_no, chunks.title, "
                "chunks.text, documents.title AS document_title "
                "FROM chunks "
                "JOIN document_versions ON document_versions.id = chunks.version_id "
                "JOIN documents ON documents.id = document_versions.document_id "
                "WHERE chunks.id = :id AND document_versions.status = 'ready'"
            ),
            {"id": chunk_id},
        ).fetchone()
        try:
            if chunk is None:
                raise HTTPException(404)
            check_role(connection, chunk.kb_id, user, {"owner", "editor", "reader"}, "")
        except HTTPException as error:
            # Același răspuns pentru un fragment inexistent și pentru unul
            # dintr-o bază străină, ca să nu se afle că fragmentul există.
            raise HTTPException(404, "Fragmentul nu există.") from error
    return {
        "chunk_id": str(chunk.id),
        "document_title": chunk.document_title,
        "page_no": chunk.page_no,
        "title": chunk.title,
        "text": chunk.text,
    }
