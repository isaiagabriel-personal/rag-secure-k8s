"""${message}

Migrarea ${up_revision}; vine după: ${down_revision | comma,n}.
"""

from alembic import op

# Numărul acestei migrări și al celei de dinaintea ei. După ele stabilește
# Alembic ordinea în care se aplică migrările.
revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
# Câmpuri cerute de Alembic, nefolosite aici: servesc la istorii de migrări
# cu mai multe ramuri.
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}


def upgrade() -> None:
    """Aplică schimbarea."""
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    """Desface schimbarea."""
    ${downgrades if downgrades else "pass"}
