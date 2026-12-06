"""Tokenurile de reîmprospătare.

Migrarea 0006; vine după: 0005.

Creează tabela refresh_tokens: câte un rând pentru fiecare token de
reîmprospătare valabil. Cu un asemenea token, un utilizator autentificat
primește un token de acces nou fără să-și mai scrie parola. Un token există
cât timp există rândul lui; ștergerea rândului îl anulează.
"""

from alembic import op

# Numărul acestei migrări și al celei de dinaintea ei. După ele stabilește
# Alembic ordinea în care se aplică migrările.
revision = "0006"
down_revision = "0005"
# Câmpuri cerute de Alembic, nefolosite aici: servesc la istorii de migrări
# cu mai multe ramuri.
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Aplică schimbarea."""
    op.execute(
        """
        CREATE TABLE refresh_tokens (
            -- Amprenta SHA-256 a tokenului, scrisă în hexazecimal. Tokenul
            -- însuși nu se păstrează. Rândul e căutat după ea.
            token_hash text PRIMARY KEY,
            -- Contul căruia îi aparține tokenul. La ștergerea contului
            -- dispar și tokenurile lui.
            user_id    uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
            -- Momentul de la care tokenul nu mai e acceptat.
            expires_at timestamptz NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )


def downgrade() -> None:
    """Desface schimbarea."""
    op.execute("DROP TABLE refresh_tokens")
