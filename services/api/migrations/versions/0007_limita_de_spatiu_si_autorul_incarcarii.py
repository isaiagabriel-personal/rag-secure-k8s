"""Limita de spațiu a unui cont și autorul fiecărei încărcări.

Migrarea 0007; vine după: 0006.

Fiecare cont are o limită pentru mărimea totală a fișierelor pe care le-a
încărcat. Ca suma să poată fi calculată, fiecare versiune de document ține
minte contul care a încărcat-o. Tot aici: același fișier nu poate fi
încărcat de două ori în aceeași bază de cunoștințe.
"""

from alembic import op

# Numărul acestei migrări și al celei de dinaintea ei. După ele stabilește
# Alembic ordinea în care se aplică migrările.
revision = "0007"
down_revision = "0006"
# Câmpuri cerute de Alembic, nefolosite aici: servesc la istorii de migrări
# cu mai multe ramuri.
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Aplică schimbarea."""
    # Câți octeți are voie să ocupe, în total, fișierele încărcate de cont.
    # Valoarea implicită, primită și de conturile existente, e 5 GB
    # (5 × 1024 × 1024 × 1024).
    op.execute(
        """
        ALTER TABLE users
            ADD COLUMN storage_limit_bytes bigint NOT NULL DEFAULT 5368709120
                CHECK (storage_limit_bytes >= 0)
        """
    )
    # Contul care a încărcat versiunea. Coloana nu are valoare implicită, deci
    # migrarea se aplică doar pe o tabelă fără rânduri. Un cont care a
    # încărcat fișiere nu poate fi șters cât timp ele există.
    op.execute(
        """
        ALTER TABLE document_versions
            ADD COLUMN uploaded_by uuid NOT NULL
                REFERENCES users (id) ON DELETE RESTRICT
        """
    )
    # Index pentru suma mărimilor fișierelor unui cont, calculată la fiecare
    # încărcare.
    op.execute(
        "CREATE INDEX document_versions_uploaded_by_idx "
        "ON document_versions (uploaded_by)"
    )
    # Aceeași amprentă apare o singură dată într-o bază de cunoștințe. Regula
    # ține și la două încărcări simultane ale aceluiași fișier. În baze
    # diferite, același fișier poate fi încărcat.
    op.execute(
        """
        ALTER TABLE document_versions
            ADD CONSTRAINT document_versions_kb_sha256_key UNIQUE (kb_id, sha256)
        """
    )


def downgrade() -> None:
    """Desface schimbarea."""
    op.execute(
        "ALTER TABLE document_versions DROP CONSTRAINT document_versions_kb_sha256_key"
    )
    op.execute("DROP INDEX document_versions_uploaded_by_idx")
    op.execute("ALTER TABLE document_versions DROP COLUMN uploaded_by")
    op.execute("ALTER TABLE users DROP COLUMN storage_limit_bytes")
