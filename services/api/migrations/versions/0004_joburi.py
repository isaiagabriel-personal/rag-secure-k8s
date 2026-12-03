"""Joburi.

Migrarea 0004; vine după: 0003.

Creează tabela jobs: evidența etapelor de prelucrare prin care trece fiecare
versiune de document. Un rând spune ce etapă e, pentru ce versiune, în ce
stare a ajuns și de câte ori a fost încercată. Din ea se vede unde s-a oprit
un document și se calculează duratele de prelucrare.
"""

from alembic import op

# Numărul acestei migrări și al celei de dinaintea ei. După ele stabilește
# Alembic ordinea în care se aplică migrările.
revision = "0004"
down_revision = "0003"
# Câmpuri cerute de Alembic, nefolosite aici: servesc la istorii de migrări
# cu mai multe ramuri.
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Aplică schimbarea."""
    op.execute(
        """
        CREATE TABLE jobs (
            id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            -- Etapa: ocr (scoaterea textului din fișier) sau index (tăierea
            -- în fragmente și vectorizarea).
            type        text NOT NULL CHECK (type IN ('ocr', 'index')),
            version_id  uuid NOT NULL,
            kb_id       uuid NOT NULL,
            status      text NOT NULL DEFAULT 'queued' CHECK (status IN (
                'queued', 'running', 'done', 'failed'
            )),
            -- De câte ori a fost încercată etapa.
            attempts    integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
            -- Eroarea ultimei încercări eșuate.
            last_error  text,
            created_at  timestamptz NOT NULL DEFAULT now(),
            -- Gol (NULL) cât timp etapa nu s-a încheiat.
            finished_at timestamptz,
            FOREIGN KEY (version_id, kb_id)
                REFERENCES document_versions (id, kb_id) ON DELETE CASCADE,
            -- O etapă există o singură dată pentru o versiune. Un mesaj
            -- livrat de două ori din coadă regăsește același rând, în loc să
            -- pornească a doua prelucrare.
            UNIQUE (version_id, type)
        )
        """
    )
    # Index pentru căutarea joburilor după stare, de exemplu a celor eșuate.
    op.execute("CREATE INDEX jobs_status_idx ON jobs (status)")


def downgrade() -> None:
    """Desface schimbarea."""
    op.execute("DROP TABLE jobs")
