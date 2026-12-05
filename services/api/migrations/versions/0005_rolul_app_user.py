"""Rolul app_user.

Migrarea 0005; vine după: 0004.

Creează rolul app_user: utilizatorul PostgreSQL cu care se conectează api.
Rolul poate citi și scrie rânduri în tabelele aplicației. Nu poate crea,
modifica sau șterge tabele și nu poate crea alți utilizatori. Parola lui vine
din variabila de mediu APP_USER_PASSWORD.
"""

import os

from alembic import op

# Numărul acestei migrări și al celei de dinaintea ei. După ele stabilește
# Alembic ordinea în care se aplică migrările.
revision = "0005"
down_revision = "0004"
# Câmpuri cerute de Alembic, nefolosite aici: servesc la istorii de migrări
# cu mai multe ramuri.
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Aplică schimbarea."""
    password = os.environ["APP_USER_PASSWORD"]
    # CREATE ROLE nu primește parola ca parametru separat: ea e lipită în
    # textul comenzii. De aceea sunt acceptate doar litere și cifre, care nu
    # pot schimba înțelesul comenzii.
    if not password.isalnum():
        raise ValueError("APP_USER_PASSWORD poate conține doar litere și cifre.")
    # LOGIN: rolul se poate conecta la bază.
    op.execute(f"CREATE ROLE app_user LOGIN PASSWORD '{password}'")
    # Drepturi asupra rândurilor din tabelele care există deja: citire,
    # adăugare, modificare și ștergere.
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_user"
    )
    # Tabela în care Alembic ține numărul ultimei migrări aplicate nu e a
    # aplicației.
    op.execute("REVOKE ALL ON alembic_version FROM app_user")
    # Aceleași drepturi, date automat pentru tabelele create de migrările
    # viitoare.
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user"
    )


def downgrade() -> None:
    """Desface schimbarea."""
    # Retrage toate drepturile rolului, apoi îl șterge.
    op.execute("DROP OWNED BY app_user")
    op.execute("DROP ROLE app_user")
