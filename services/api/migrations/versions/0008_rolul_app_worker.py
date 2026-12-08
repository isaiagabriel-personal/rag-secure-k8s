"""Rolul app_worker.

Migrarea 0008; vine după: 0007.

Creează rolul app_worker: utilizatorul PostgreSQL cu care se conectează
worker. Rolul are drepturi doar pe tabelele de care are nevoie prelucrarea
documentelor. Nu poate citi conturile, tokenurile, bazele de cunoștințe sau
membrii lor. Parola lui vine din variabila de mediu APP_WORKER_PASSWORD.
"""

import os

from alembic import op

# Numărul acestei migrări și al celei de dinaintea ei. După ele stabilește
# Alembic ordinea în care se aplică migrările.
revision = "0008"
down_revision = "0007"
# Câmpuri cerute de Alembic, nefolosite aici: servesc la istorii de migrări
# cu mai multe ramuri.
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Aplică schimbarea."""
    password = os.environ["APP_WORKER_PASSWORD"]
    # CREATE ROLE nu primește parola ca parametru separat: ea e lipită în
    # textul comenzii. De aceea sunt acceptate doar litere și cifre, care nu
    # pot schimba înțelesul comenzii.
    if not password.isalnum():
        raise ValueError("APP_WORKER_PASSWORD poate conține doar litere și cifre.")
    # LOGIN: rolul se poate conecta la bază.
    op.execute(f"CREATE ROLE app_worker LOGIN PASSWORD '{password}'")
    # Versiunile documentelor: citește unde e fișierul și scrie starea
    # prelucrării.
    op.execute("GRANT SELECT, UPDATE ON document_versions TO app_worker")
    # Paginile: scrie textul extras; la o prelucrare reluată le șterge întâi
    # pe cele scrise de încercarea dinainte.
    op.execute("GRANT SELECT, INSERT, DELETE ON pages TO app_worker")
    # Joburile: numără încercările și scrie starea și eroarea. Rândul e creat
    # de api, la încărcarea documentului.
    op.execute("GRANT SELECT, UPDATE ON jobs TO app_worker")
    # Rolul nu primește drepturi pe celelalte tabele și nici pe cele create
    # de migrările viitoare.


def downgrade() -> None:
    """Desface schimbarea."""
    # Retrage toate drepturile rolului, apoi îl șterge.
    op.execute("DROP OWNED BY app_worker")
    op.execute("DROP ROLE app_worker")
