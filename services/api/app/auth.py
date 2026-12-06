"""Rutele de autentificare."""

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Row, text

from app.db import get_engine
from app.passwords import DUMMY_HASH, hash_password, password_matches
from app.tokens import create_access_token, read_access_token

# Grupul rutelor din acest fișier; app/main.py îl adaugă la aplicație.
router = APIRouter()


class RegisterRequest(BaseModel):
    """Datele trimise la înregistrare, cu regulile pe care trebuie să le respecte."""

    # Un singur @, cu text de ambele părți și fără spații.
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    display_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=12, max_length=128)


@router.post("/api/auth/register")
def register(body: RegisterRequest):
    """Creează un cont, dacă adresa de e-mail nu are deja unul.

    Răspunsul e același în ambele cazuri, ca ruta să nu spună nimănui ce
    adrese au cont.
    """
    # Tabela users cere adresa cu litere mici.
    email = body.email.lower()
    password_hash = hash_password(body.password)
    with get_engine().begin() as connection:
        # ON CONFLICT DO NOTHING: dacă adresa există deja, nu se inserează
        # nimic și contul existent rămâne neschimbat.
        connection.execute(
            text(
                "INSERT INTO users (email, display_name, password_hash) "
                "VALUES (:email, :display_name, :password_hash) "
                "ON CONFLICT (email) DO NOTHING"
            ),
            {
                "email": email,
                "display_name": body.display_name,
                "password_hash": password_hash,
            },
        )
    return {
        "detail": "Dacă adresa nu avea deja cont, contul a fost creat. Autentifică-te."
    }


class LoginRequest(BaseModel):
    """Datele trimise la autentificare."""

    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


@router.post("/api/auth/login")
def login(body: LoginRequest):
    """Întoarce un token de acces dacă adresa și parola se potrivesc.

    Răspunsul de refuz e același, ca mesaj și ca durată, fie că adresa nu
    are cont, fie că parola e greșită.
    """
    with get_engine().begin() as connection:
        user = connection.execute(
            text("SELECT id, password_hash FROM users WHERE email = :email"),
            {"email": body.email.lower()},
        ).fetchone()
    if user is None:
        # Adresa nu are cont: comparația se face oricum, cu amprenta de
        # umplutură, și nu poate reuși.
        password_matches(body.password, DUMMY_HASH)
        password_ok = False
    else:
        password_ok = password_matches(body.password, user.password_hash)
    if not password_ok:
        raise HTTPException(status_code=401, detail="Adresă sau parolă greșită.")
    return {"access_token": create_access_token(str(user.id)), "token_type": "bearer"}


def current_user(authorization: str | None = Header(default=None)) -> Row:
    """Întoarce contul al cărui token de acces a fost trimis, sau refuză cu 401.

    Rutele protejate o primesc prin Depends: FastAPI o rulează înaintea rutei
    și îi dă rutei contul întors.
    """
    # Tokenul vine în antetul Authorization, după cuvântul „Bearer".
    if authorization is None or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Lipsește tokenul de acces.")
    user_id = read_access_token(authorization.removeprefix("Bearer "))
    if user_id is None:
        raise HTTPException(
            status_code=401, detail="Token de acces invalid sau expirat."
        )
    with get_engine().begin() as connection:
        user = connection.execute(
            text("SELECT id, email, display_name, is_admin FROM users WHERE id = :id"),
            {"id": user_id},
        ).fetchone()
    if user is None:
        # Tokenul e valid, dar contul nu mai există. Răspunsul e cel de la
        # tokenul invalid, ca să nu spună că acel cont a existat.
        raise HTTPException(
            status_code=401, detail="Token de acces invalid sau expirat."
        )
    return user


@router.get("/api/auth/me")
def me(user: Row = Depends(current_user)):
    """Întoarce datele contului autentificat."""
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "is_admin": user.is_admin,
    }
