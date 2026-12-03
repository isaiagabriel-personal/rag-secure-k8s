"""Fragmente și căutare.

Migrarea 0003; vine după: 0002.

Creează tabela chunks: fragmentele de text pe care se face căutarea. Fiecare
fragment ține textul și două forme pregătite pentru căutare:

    tsv        cuvintele fragmentului, pentru căutarea pe cuvinte
    embedding  vectorul fragmentului, pentru căutarea după înțeles

Tot aici se instalează cele două extensii PostgreSQL de care au nevoie:
vector (tipul de coloană pentru vectori) și unaccent (scoaterea diacriticelor).
"""

from alembic import op

# Numărul acestei migrări și al celei de dinaintea ei. După ele stabilește
# Alembic ordinea în care se aplică migrările.
revision = "0003"
down_revision = "0002"
# Câmpuri cerute de Alembic, nefolosite aici: servesc la istorii de migrări
# cu mai multe ramuri.
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Aplică schimbarea."""
    # O extensie adaugă bazei tipuri și funcții noi. Amândouă trebuie să fie
    # deja instalate pe server; aici sunt doar pornite în această bază.
    op.execute("CREATE EXTENSION vector")
    op.execute("CREATE EXTENSION unaccent")

    # Regulile după care un text e desfăcut în cuvinte de căutat. Pornesc de
    # la regulile pentru română ale PostgreSQL și adaugă un pas înaintea lor:
    # fiecare cuvânt trece întâi prin unaccent (pierde diacriticele), apoi prin
    # romanian_stem (e adus la rădăcină: „tensiunii" devine „tensiun").
    # Rezultat: „țintă" și „tinta" ajung la aceeași formă, deci o întrebare
    # scrisă fără diacritice găsește textul scris cu ele.
    op.execute("CREATE TEXT SEARCH CONFIGURATION romanian_unaccent (COPY = romanian)")
    op.execute(
        """
        ALTER TEXT SEARCH CONFIGURATION romanian_unaccent
            ALTER MAPPING FOR asciiword, asciihword, hword_asciipart,
                              word, hword, hword_part
            WITH unaccent, romanian_stem
        """
    )

    op.execute(
        """
        CREATE TABLE chunks (
            id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            version_id uuid NOT NULL,
            kb_id      uuid NOT NULL,
            -- Pagina de pe care începe fragmentul; din ea se face trimiterea
            -- la sursă în răspuns.
            page_no    integer NOT NULL CHECK (page_no > 0),
            -- Al câtelea fragment din versiune, începând de la 0.
            chunk_no   integer NOT NULL CHECK (chunk_no >= 0),
            -- Textul fragmentului, cu diacritice: cel arătat modelului și
            -- utilizatorului.
            text       text NOT NULL,
            -- Cuvintele fragmentului, pregătite pentru căutare. Coloană
            -- calculată: baza o completează singură din „text", la fiecare
            -- inserare sau modificare, deci nu poate rămâne în urmă.
            tsv        tsvector GENERATED ALWAYS AS (
                to_tsvector('romanian_unaccent', text)
            ) STORED,
            -- Vectorul fragmentului: 1024 de numere, câte produce modelul
            -- de vectorizare bge-m3.
            embedding  vector(1024) NOT NULL,
            -- Fragmentul provine dintr-o pagină marcată ca suspectă.
            suspicious boolean NOT NULL DEFAULT false,
            FOREIGN KEY (version_id, kb_id)
                REFERENCES document_versions (id, kb_id) ON DELETE CASCADE,
            -- Un fragment apare o singură dată într-o versiune.
            UNIQUE (version_id, chunk_no)
        )
        """
    )
    # Index pentru căutarea pe cuvinte. GIN ține, pentru fiecare cuvânt, lista
    # fragmentelor în care apare.
    op.execute("CREATE INDEX chunks_tsv_idx ON chunks USING gin (tsv)")
    # Index pentru căutarea celor mai apropiați vectori. HNSW e un graf prin
    # care se ajunge repede la vecinii unui vector, fără a-i compara pe toți.
    # vector_cosine_ops: apropierea se măsoară prin unghiul dintre vectori.
    op.execute(
        "CREATE INDEX chunks_embedding_idx ON chunks "
        "USING hnsw (embedding vector_cosine_ops)"
    )
    # Index pentru filtrarea pe baza de cunoștințe, prezentă în orice căutare.
    op.execute("CREATE INDEX chunks_kb_id_idx ON chunks (kb_id)")


def downgrade() -> None:
    """Desface schimbarea."""
    op.execute("DROP TABLE chunks")
    op.execute("DROP TEXT SEARCH CONFIGURATION romanian_unaccent")
    op.execute("DROP EXTENSION unaccent")
    op.execute("DROP EXTENSION vector")
