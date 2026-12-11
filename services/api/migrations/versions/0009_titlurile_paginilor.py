"""Titlurile paginilor.

Migrarea 0009; vine după: 0008.

Adaugă coloana pages.titles: titlurile găsite în fiecare pagină, în ordinea
din pagină. Le scrie worker la citirea documentului și le folosește
împărțirea textului în fragmente.
"""

from alembic import op

# Numărul acestei migrări și al celei de dinaintea ei. După ele stabilește
# Alembic ordinea în care se aplică migrările.
revision = "0009"
down_revision = "0008"
# Câmpuri cerute de Alembic, nefolosite aici: servesc la istorii de migrări
# cu mai multe ramuri.
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Aplică schimbarea."""
    # text[]: o listă de texte. Paginile scrise până acum și cele fără
    # titluri au lista goală.
    op.execute("ALTER TABLE pages ADD COLUMN titles text[] NOT NULL DEFAULT '{}'")


def downgrade() -> None:
    """Desface schimbarea."""
    op.execute("ALTER TABLE pages DROP COLUMN titles")
