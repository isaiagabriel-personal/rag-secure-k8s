"""Row-Level Security pe documente, versiuni, pagini și fragmente.

Migrarea 0012; vine după: 0011.

A doua barieră a accesului, după verificarea rolului din api: chiar dacă o
rută din api ar uita să filtreze după baza de cunoștințe, PostgreSQL nu-i dă
rânduri din bazele la care contul nu e membru.

Cum află PostgreSQL cine întreabă: api pune, la începutul fiecărei tranzacții,
id-ul contului în setarea app.user_id (app/access.py). Fără setare, politica
nu lasă să treacă niciun rând.

Politicile:
  app_user    vede și scrie doar rândurile din bazele în care contul e membru;
              un administrator (users.is_admin) le vede pe toate.
  app_worker  vede și scrie tot: prelucrează documentele oricărei baze și nu
              lucrează în numele unui cont.
Proprietarul tabelelor (administratorul bazei, cu care rulează migrările) nu
e supus politicilor.
"""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

# Tabelele cu rânduri dintr-o bază de cunoștințe; fiecare are coloana kb_id.
TABLES = ["documents", "document_versions", "pages", "chunks"]

# Contul din tranzacție. current_setting(..., true) întoarce NULL în loc de
# eroare când setarea lipsește; nullif transformă în NULL și textul gol, pe
# care îl lasă în urmă o setare locală după încheierea tranzacției. Cu NULL,
# nicio comparație nu reușește, deci nu trece niciun rând.
CURRENT_USER = "nullif(current_setting('app.user_id', true), '')::uuid"

# Condiția pentru app_user: administrator sau membru al bazei rândului.
MEMBER_OR_ADMIN = (
    f"EXISTS (SELECT 1 FROM users WHERE id = {CURRENT_USER} AND is_admin) "
    f"OR kb_id IN (SELECT kb_id FROM kb_members WHERE user_id = {CURRENT_USER})"
)


def upgrade() -> None:
    """Aplică schimbarea."""
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        # USING filtrează rândurile citite, modificate și șterse; WITH CHECK
        # refuză rândurile noi sau modificate care n-ar trece de aceeași regulă.
        op.execute(
            f"CREATE POLICY {table}_app_user ON {table} TO app_user "
            f"USING ({MEMBER_OR_ADMIN}) WITH CHECK ({MEMBER_OR_ADMIN})"
        )
        op.execute(
            f"CREATE POLICY {table}_app_worker ON {table} TO app_worker "
            "USING (true) WITH CHECK (true)"
        )


def downgrade() -> None:
    """Anulează schimbarea."""
    for table in TABLES:
        op.execute(f"DROP POLICY {table}_app_worker ON {table}")
        op.execute(f"DROP POLICY {table}_app_user ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
