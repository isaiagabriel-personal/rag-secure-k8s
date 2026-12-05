"""Rutele de autentificare."""

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.db import get_engine
from app.passwords import hash_password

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
