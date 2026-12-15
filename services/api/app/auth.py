"""Rutele de autentificare."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import Row, text

from app.passwords import DUMMY_HASH, hash_password, password_matches
from app.tokens import (
    REFRESH_TOKEN_DAYS,
    create_access_token,
    hash_refresh_token,
    new_refresh_token,
    read_access_token,
)
from common.database import get_engine

# Grupul rutelor din acest fișier; app/main.py îl adaugă la aplicație.
router = APIRouter()

# Numele cookie-ului în care browserul ține tokenul de reîmprospătare.
REFRESH_COOKIE = "refresh_token"


class RegisterRequest(BaseModel):
    """Datele unui cont nou, cu regulile pe care trebuie să le respecte."""

    # Un singur @, cu text de ambele părți și fără spații.
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    display_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=12, max_length=128)


class LoginRequest(BaseModel):
    """Datele trimise la autentificare."""

    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


def issue_refresh_token(connection, response: Response, user_id) -> None:
    """Emite un token de reîmprospătare: amprenta în bază, tokenul în cookie.

    connection este conexiunea deschisă de rută; inserarea face parte din
    tranzacția ei.
    """
    token = new_refresh_token()
    connection.execute(
        text(
            "INSERT INTO refresh_tokens (token_hash, user_id, expires_at) "
            "VALUES (:token_hash, :user_id, :expires_at)"
        ),
        {
            "token_hash": hash_refresh_token(token),
            "user_id": user_id,
            "expires_at": datetime.now(UTC) + timedelta(days=REFRESH_TOKEN_DAYS),
        },
    )
    # httponly: codul din pagină nu poate citi cookie-ul. secure: browserul
    # îl trimite doar pe HTTPS. samesite strict: doar la cererile pornite din
    # pagina aplicației. path: doar la rutele de autentificare. max_age: cât
    # îl păstrează browserul, în secunde.
    response.set_cookie(
        key=REFRESH_COOKIE,
        value=token,
        max_age=REFRESH_TOKEN_DAYS * 24 * 3600,
        path="/api/auth",
        httponly=True,
        secure=True,
        samesite="strict",
    )


@router.post("/api/auth/login")
def login(body: LoginRequest, response: Response):
    """Întoarce un token de acces dacă adresa și parola se potrivesc.

    Tokenul de reîmprospătare pleacă în același răspuns, într-un cookie.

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
    with get_engine().begin() as connection:
        # Tokenurile expirate ale contului nu mai folosesc la nimic.
        connection.execute(
            text(
                "DELETE FROM refresh_tokens "
                "WHERE user_id = :user_id AND expires_at < now()"
            ),
            {"user_id": user.id},
        )
        issue_refresh_token(connection, response, user.id)
    return {"access_token": create_access_token(str(user.id)), "token_type": "bearer"}


@router.post("/api/auth/refresh")
def refresh(response: Response, refresh_token: str | None = Cookie(default=None)):
    """Schimbă tokenul de reîmprospătare din cookie pe un token de acces nou.

    Tokenul primit e șters și în locul lui e emis altul: fiecare token de
    reîmprospătare poate fi folosit o singură dată.
    """
    # Parametrul refresh_token e completat din cookie-ul cu același nume
    # (REFRESH_COOKIE).
    if refresh_token is None:
        raise HTTPException(
            status_code=401, detail="Sesiune expirată. Autentifică-te din nou."
        )
    with get_engine().begin() as connection:
        # Verificarea și ștergerea sunt o singură comandă: din două cereri
        # sosite în același timp cu același token, doar una șterge rândul și
        # primește user_id; cealaltă nu primește nimic.
        row = connection.execute(
            text(
                "DELETE FROM refresh_tokens "
                "WHERE token_hash = :token_hash AND expires_at > now() "
                "RETURNING user_id"
            ),
            {"token_hash": hash_refresh_token(refresh_token)},
        ).fetchone()
        if row is not None:
            issue_refresh_token(connection, response, row.user_id)
    if row is None:
        # Token necunoscut, expirat sau deja folosit: același răspuns.
        raise HTTPException(
            status_code=401, detail="Sesiune expirată. Autentifică-te din nou."
        )
    return {
        "access_token": create_access_token(str(row.user_id)),
        "token_type": "bearer",
    }


@router.post("/api/auth/logout")
def logout(response: Response, refresh_token: str | None = Cookie(default=None)):
    """Anulează tokenul de reîmprospătare din cookie și cere ștergerea cookie-ului.

    Răspunsul e același și când cookie-ul lipsește sau tokenul nu e cunoscut.
    """
    if refresh_token is not None:
        with get_engine().begin() as connection:
            connection.execute(
                text("DELETE FROM refresh_tokens WHERE token_hash = :token_hash"),
                {"token_hash": hash_refresh_token(refresh_token)},
            )
    # Calea e cea cu care a fost setat cookie-ul; browserul îl șterge doar
    # dacă se potrivește.
    response.delete_cookie(key=REFRESH_COOKIE, path="/api/auth")
    return {"detail": "Sesiune închisă."}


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


@router.post("/api/auth/register", status_code=201)
def register(body: RegisterRequest, admin: Row = Depends(current_user)):
    """Creează un cont. Doar administratorul are voie.

    Întoarce id-ul contului nou: cu el contul e adăugat apoi ca membru
    într-o bază de cunoștințe.
    """
    if not admin.is_admin:
        raise HTTPException(
            status_code=403, detail="Doar administratorul poate crea conturi."
        )
    # Tabela users cere adresa cu litere mici.
    email = body.email.lower()
    password_hash = hash_password(body.password)
    with get_engine().begin() as connection:
        # RETURNING id: baza întoarce rândul inserat. Dacă adresa exista,
        # ON CONFLICT DO NOTHING nu inserează nimic, contul existent rămâne
        # neschimbat și nu se întoarce niciun rând.
        row = connection.execute(
            text(
                "INSERT INTO users (email, display_name, password_hash) "
                "VALUES (:email, :display_name, :password_hash) "
                "ON CONFLICT (email) DO NOTHING "
                "RETURNING id"
            ),
            {
                "email": email,
                "display_name": body.display_name,
                "password_hash": password_hash,
            },
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=409, detail="Adresa are deja cont.")
    return {"id": str(row.id), "email": email}


class ChangePasswordRequest(BaseModel):
    """Parola de acum și cea nouă, cu aceleași reguli ca la crearea contului."""

    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


# Ruta stă sub /api/auth, deci trece prin limita de cereri din Traefik: cine
# are tokenul de acces nu poate încerca la nesfârșit parola de acum.
@router.post("/api/auth/password", status_code=204)
def change_password(
    body: ChangePasswordRequest, response: Response, user: Row = Depends(current_user)
):
    """Schimbă parola contului autentificat.

    Cere parola de acum. După schimbare, toate sesiunile contului (tokenurile
    de reîmprospătare) sunt anulate, deci și cele de pe alte dispozitive.
    """
    with get_engine().begin() as connection:
        password_hash = connection.execute(
            text("SELECT password_hash FROM users WHERE id = :id"), {"id": user.id}
        ).scalar()
    if not password_matches(body.current_password, password_hash):
        raise HTTPException(status_code=403, detail="Parola de acum nu e corectă.")
    new_hash = hash_password(body.new_password)
    with get_engine().begin() as connection:
        connection.execute(
            text("UPDATE users SET password_hash = :hash WHERE id = :id"),
            {"hash": new_hash, "id": user.id},
        )
        connection.execute(
            text("DELETE FROM refresh_tokens WHERE user_id = :id"), {"id": user.id}
        )
    response.delete_cookie(key=REFRESH_COOKIE, path="/api/auth")
