"""Documente, versiuni și pagini.

Migrarea 0002; vine după: 0001.

Creează tabelele prin care trece un document urcat:

    documents          documentul ca titlu, într-o bază de cunoștințe
    document_versions  fișierul urcat efectiv și starea prelucrării lui
    pages              textul fiecărei pagini, scos din fișier

Fiecare tabelă ține și kb_id, baza de cunoștințe de care aparține rândul, deși
el s-ar putea afla urcând din tabelă în tabelă. Regulile de acces pe rânduri
se scriu pe această coloană, deci trebuie să fie la îndemână în fiecare tabelă.
"""

from alembic import op

# Numărul acestei migrări și al celei de dinaintea ei. După ele stabilește
# Alembic ordinea în care se aplică migrările.
revision = "0002"
down_revision = "0001"
# Câmpuri cerute de Alembic, nefolosite aici: servesc la istorii de migrări
# cu mai multe ramuri.
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Aplică schimbarea."""
    op.execute(
        """
        CREATE TABLE documents (
            id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            -- Baza de cunoștințe în care se află documentul.
            kb_id      uuid NOT NULL REFERENCES knowledge_bases (id) ON DELETE CASCADE,
            title      text NOT NULL,
            tags       text[] NOT NULL DEFAULT '{}',
            created_at timestamptz NOT NULL DEFAULT now(),
            -- Perechea (id, kb_id) declarată unică, ca tabelele de mai jos să
            -- poată arăta spre ea: așa baza garantează că o versiune poartă
            -- același kb_id ca documentul ei.
            UNIQUE (id, kb_id)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE document_versions (
            id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            document_id      uuid NOT NULL,
            kb_id            uuid NOT NULL,
            -- Unde se află fișierul în stocarea de fișiere.
            blob_path        text NOT NULL,
            -- Amprenta fișierului: 64 de caractere hexazecimale. Două fișiere
            -- identice au aceeași amprentă.
            sha256           text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
            size_bytes       bigint NOT NULL CHECK (size_bytes > 0),
            -- Numărul de pagini; necunoscut (NULL) până când fișierul e citit.
            pages_count      integer CHECK (pages_count > 0),
            -- Starea prelucrării, în ordinea în care se succed etapele.
            status           text NOT NULL DEFAULT 'uploaded' CHECK (status IN (
                'uploaded', 'ocr_running', 'ocr_done', 'quarantined',
                'indexing', 'ready', 'failed'
            )),
            -- Câte pagini au fost marcate ca suspecte.
            suspicious_pages integer NOT NULL DEFAULT 0 CHECK (suspicious_pages >= 0),
            -- Mesajul de eroare, dacă prelucrarea a eșuat.
            error            text,
            created_at       timestamptz NOT NULL DEFAULT now(),
            -- Versiunea aparține unui document din aceeași bază de cunoștințe.
            FOREIGN KEY (document_id, kb_id)
                REFERENCES documents (id, kb_id) ON DELETE CASCADE,
            -- Același fișier nu poate fi urcat de două ori în același document.
            UNIQUE (document_id, sha256),
            -- Perechea (id, kb_id) declarată unică, ca alte tabele să poată
            -- arăta spre ea cu o cheie străină din două coloane.
            UNIQUE (id, kb_id)
        )
        """
    )
    # Versiunea din care se răspunde acum la întrebări. Coloana se adaugă după
    # crearea ambelor tabele, fiindcă ele arată una spre alta. E goală (NULL)
    # până când prima versiune ajunge în starea „ready".
    op.execute(
        """
        ALTER TABLE documents
            ADD COLUMN current_version_id uuid
                REFERENCES document_versions (id) ON DELETE SET NULL
        """
    )
    op.execute(
        """
        CREATE TABLE pages (
            id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            version_id         uuid NOT NULL,
            kb_id              uuid NOT NULL,
            -- Numărul paginii în fișier, începând de la 1.
            page_no            integer NOT NULL CHECK (page_no > 0),
            -- Textul paginii, curățat, cu diacritice.
            text               text NOT NULL,
            -- Cât de sigură a fost recunoașterea textului, între 0 și 1.
            -- Gol (NULL) la paginile cu text propriu, care nu trec prin OCR.
            ocr_confidence     real CHECK (ocr_confidence BETWEEN 0 AND 1),
            -- Pagina conține text ascuns sau alte semne de manipulare.
            suspicious         boolean NOT NULL DEFAULT false,
            -- De ce a fost marcată: white_text, tiny_font, offpage,
            -- zero_width, metadata.
            suspicious_reasons text[] NOT NULL DEFAULT '{}',
            FOREIGN KEY (version_id, kb_id)
                REFERENCES document_versions (id, kb_id) ON DELETE CASCADE,
            -- O pagină apare o singură dată într-o versiune. Dacă prelucrarea
            -- e reluată, pagina e rescrisă, nu dublată.
            UNIQUE (version_id, page_no)
        )
        """
    )
    # Indexuri pentru întrebările puse des: documentele unei baze și
    # versiunile aflate într-o anumită stare.
    op.execute("CREATE INDEX documents_kb_id_idx ON documents (kb_id)")
    op.execute(
        "CREATE INDEX document_versions_status_idx ON document_versions (status)"
    )


def downgrade() -> None:
    """Desface schimbarea."""
    # Întâi coloana prin care documents arată spre document_versions; altfel
    # niciuna dintre cele două tabele n-ar putea fi ștearsă prima.
    op.execute("ALTER TABLE documents DROP COLUMN current_version_id")
    op.execute("DROP TABLE pages")
    op.execute("DROP TABLE document_versions")
    op.execute("DROP TABLE documents")
