"""Compatibility release B: API reads notes; retain description for rollback to A."""
revision = 'lab06_read_notes'
down_revision = 'lab06_expand_notes'
branch_labels = None
depends_on = None


def upgrade():
    # Deliberately no DDL. The previous release must remain usable until contract.
    pass


def downgrade():
    pass
