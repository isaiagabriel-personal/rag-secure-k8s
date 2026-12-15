"""Conversațiile și mesajele.

Migrarea 0011; vine după: 0010.

Creează tabelele conversations și messages. O conversație aparține unui
singur cont. Fiecare rând din messages e un schimb: întrebarea utilizatorului
și răspunsul final al modelului, cu interogările scrise de model pentru
unealta de căutare și cu fragmentele intrate în prompt. Istoricul pus în
prompt la o întrebare nouă e format din ultimele schimburi ale conversației.
"""

from alembic import op

# Numărul acestei migrări și al celei de dinaintea ei. După ele stabilește
# Alembic ordinea în care se aplică migrările.
revision = "0011"
down_revision = "0010"
# Câmpuri cerute de Alembic, nefolosite aici: servesc la istorii de migrări
# cu mai multe ramuri.
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Aplică schimbarea."""
    op.execute(
        """
        CREATE TABLE conversations (
            id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            -- Contul care a pornit conversația; doar el o vede. La ștergerea
            -- contului dispar și conversațiile lui.
            user_id    uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
            -- Începutul primei întrebări, afișat în lista de conversații.
            title      text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            -- Momentul ultimului schimb; lista e ordonată după el.
            updated_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    # Lista de conversații a unui cont, cele mai recente primele.
    op.execute(
        "CREATE INDEX conversations_user_updated_idx "
        "ON conversations (user_id, updated_at DESC)"
    )
    op.execute(
        """
        CREATE TABLE messages (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            -- Conversația din care face parte schimbul; se șterge odată cu ea.
            conversation_id uuid NOT NULL
                REFERENCES conversations (id) ON DELETE CASCADE,
            -- Bazele de cunoștințe în care s-a căutat la această întrebare.
            kb_ids          uuid[] NOT NULL,
            question        text NOT NULL,
            -- Răspunsul final, fără „gândirea” modelului.
            answer          text NOT NULL,
            -- Interogările scrise de model pentru unealta de căutare; goală
            -- când modelul a răspuns fără să caute.
            queries         text[] NOT NULL DEFAULT '{}',
            -- Fragmentele intrate în prompt, cu numărul [n] primit fiecare.
            sources         jsonb NOT NULL DEFAULT '[]',
            -- Primul răspuns al modelului a încălcat regulile și s-a cerut
            -- încă o dată, cu regulile repetate.
            retried         boolean NOT NULL DEFAULT false,
            -- Și a doua încercare a eșuat, deci a căutat api, cu întrebarea
            -- utilizatorului.
            fallback        boolean NOT NULL DEFAULT false,
            -- Numele modelului care a răspuns.
            model           text NOT NULL,
            -- Durata întregului răspuns, în milisecunde.
            latency_ms      integer NOT NULL,
            created_at      timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    # Schimburile unei conversații, în ordinea în care au avut loc.
    op.execute(
        "CREATE INDEX messages_conversation_created_idx "
        "ON messages (conversation_id, created_at)"
    )


def downgrade() -> None:
    """Desface schimbarea."""
    op.execute("DROP TABLE messages")
    op.execute("DROP TABLE conversations")
