"""Titlurile fragmentelor.

Migrarea 0010; vine după: 0009.

Fiecare fragment primește titlul lui ("Ghid > 5.3 Medicamente recomandate")
și vectorul acestui titlu. Căutarea pe cuvinte (tsv) cuprinde de acum titlul
și textul împreună. Rolul app_worker primește drepturile cu care scrie
fragmentele.
"""

from alembic import op

# Numărul acestei migrări și al celei de dinaintea ei. După ele stabilește
# Alembic ordinea în care se aplică migrările.
revision = "0010"
down_revision = "0009"
# Câmpuri cerute de Alembic, nefolosite aici: servesc la istorii de migrări
# cu mai multe ramuri.
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Aplică schimbarea."""
    # Coloanele sunt obligatorii fără valoare implicită: tabela e goală când
    # rulează migrarea, deci nu există rânduri de completat.
    # Titlul fragmentului: titlul documentului, urmat de titlul secțiunii.
    op.execute("ALTER TABLE chunks ADD COLUMN title text NOT NULL")
    # Vectorul titlului, de aceeași mărime ca vectorul fragmentului.
    op.execute("ALTER TABLE chunks ADD COLUMN title_embedding vector(1024) NOT NULL")
    # Index pentru cei mai apropiați vectori de titlu, la fel ca pe embedding.
    op.execute(
        "CREATE INDEX chunks_title_embedding_idx ON chunks "
        "USING hnsw (title_embedding vector_cosine_ops)"
    )

    # Formula unei coloane calculate se poate schimba abia din PostgreSQL 17,
    # deci tsv e șters și creat din nou. Indexul lui dispare odată cu el.
    op.execute("ALTER TABLE chunks DROP COLUMN tsv")
    op.execute(
        """
        ALTER TABLE chunks ADD COLUMN tsv tsvector GENERATED ALWAYS AS (
            to_tsvector('romanian_unaccent', title || ' ' || text)
        ) STORED
        """
    )
    op.execute("CREATE INDEX chunks_tsv_idx ON chunks USING gin (tsv)")

    # Fragmentele: worker le scrie și le șterge pe cele ale unei prelucrări
    # reluate sau ale versiunii vechi. SELECT e cerut de DELETE ... WHERE,
    # care trebuie să citească rândurile ca să le aleagă.
    op.execute("GRANT SELECT, INSERT, DELETE ON chunks TO app_worker")
    # Documentele: doar id și titlu, din care se face titlul fragmentelor.
    op.execute("GRANT SELECT (id, title) ON documents TO app_worker")


def downgrade() -> None:
    """Desface schimbarea."""
    op.execute("REVOKE SELECT (id, title) ON documents FROM app_worker")
    op.execute("REVOKE SELECT, INSERT, DELETE ON chunks FROM app_worker")
    op.execute("ALTER TABLE chunks DROP COLUMN tsv")
    op.execute(
        """
        ALTER TABLE chunks ADD COLUMN tsv tsvector GENERATED ALWAYS AS (
            to_tsvector('romanian_unaccent', text)
        ) STORED
        """
    )
    op.execute("CREATE INDEX chunks_tsv_idx ON chunks USING gin (tsv)")
    op.execute("ALTER TABLE chunks DROP COLUMN title_embedding")
    op.execute("ALTER TABLE chunks DROP COLUMN title")
