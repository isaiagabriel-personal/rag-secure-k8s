"""Testele pentru amprenta parolei.

Se rulează cu: uv run pytest   (din services/api)
"""

from app.passwords import hash_password, password_matches


def test_parola_buna_se_potriveste():
    password_hash = hash_password("parola-corecta")
    assert password_matches("parola-corecta", password_hash) is True


def test_parola_gresita_nu_se_potriveste():
    # Verificarea de care depinde autentificarea: o altă parolă e refuzată.
    password_hash = hash_password("parola-corecta")
    assert password_matches("alta-parola", password_hash) is False


def test_amprenta_nu_contine_parola():
    # În baza de date ajunge doar amprenta; parola nu apare în ea.
    password_hash = hash_password("parola-corecta")
    assert "parola-corecta" not in password_hash
    assert password_hash.startswith("$argon2id$")
