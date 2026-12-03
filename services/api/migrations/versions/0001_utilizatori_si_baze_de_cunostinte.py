"""Utilizatori și baze de cunoștințe.

Migrarea 0001; prima din istoric.

Creează cele trei tabele pe care se sprijină controlul accesului:

    users            conturile
    knowledge_bases  bazele de cunoștințe (grupuri de documente)
    kb_members       cine are acces la care bază și cu ce rol
"""

from alembic import op

# Numărul acestei migrări și al celei de dinaintea ei. După ele stabilește
# Alembic ordinea în care se aplică migrările. None: nu există una înainte.
revision = "0001"
down_revision = None
# Câmpuri cerute de Alembic, nefolosite aici: servesc la istorii de migrări
# cu mai multe ramuri.
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Aplică schimbarea."""
    # op.execute trimite bazei textul SQL exact cum e scris.
    op.execute(
        """
        CREATE TABLE users (
            -- Identificatorul contului, generat de bază la inserare.
            id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            -- Adresa cu care se autentifică utilizatorul. Regula CHECK cere
            -- litere mici, ca „Ana@x.ro" și „ana@x.ro" să nu poată fi două
            -- conturi diferite.
            email         text NOT NULL UNIQUE CHECK (email = lower(email)),
            -- Numele afișat în interfață.
            display_name  text NOT NULL,
            -- Amprenta parolei (argon2); parola însăși nu se păstrează.
            password_hash text NOT NULL,
            -- Administratorul are acces la toate bazele de cunoștințe.
            is_admin      boolean NOT NULL DEFAULT false,
            created_at    timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE knowledge_bases (
            id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name        text NOT NULL,
            description text NOT NULL DEFAULT '',
            -- Cine a creat baza. RESTRICT: un cont care deține baze nu poate
            -- fi șters până când bazele nu sunt șterse sau trecute altcuiva.
            owner_id    uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
            -- Etichete libere; text[] este o listă de texte.
            tags        text[] NOT NULL DEFAULT '{}',
            created_at  timestamptz NOT NULL DEFAULT now(),
            -- Momentul ștergerii. Gol (NULL) cât timp baza e activă: o bază
            -- ștearsă e doar marcată, rândul rămâne.
            deleted_at  timestamptz
        )
        """
    )
    op.execute(
        """
        CREATE TABLE kb_members (
            -- CASCADE: când dispare baza sau contul, dispar și rândurile de
            -- membru care arătau spre ele.
            kb_id   uuid NOT NULL REFERENCES knowledge_bases (id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
            -- owner gestionează membrii, editor urcă documente, reader întreabă.
            role    text NOT NULL CHECK (role IN ('owner', 'editor', 'reader')),
            -- Cheia primară din două coloane: un utilizator apare cel mult o
            -- dată într-o bază.
            PRIMARY KEY (kb_id, user_id)
        )
        """
    )
    # Index pentru întrebarea „în ce baze e membru acest utilizator?", pusă la
    # fiecare cerere. Cheia primară începe cu kb_id, deci nu ajută la ea.
    op.execute("CREATE INDEX kb_members_user_id_idx ON kb_members (user_id)")


def downgrade() -> None:
    """Desface schimbarea."""
    # Ordinea inversă creării: întâi tabela care arată spre celelalte.
    op.execute("DROP TABLE kb_members")
    op.execute("DROP TABLE knowledge_bases")
    op.execute("DROP TABLE users")
