"""Contract only after release B stopped using the legacy SQL column."""
from alembic import op
import sqlalchemy as sa

revision = 'lab06_contract_notes'
down_revision = 'lab06_read_notes'
branch_labels = None
depends_on = None


def upgrade():
    # Fail safely rather than waiting indefinitely behind another transaction.
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute("SET LOCAL statement_timeout = '15s'")
    mismatches = op.get_bind().execute(sa.text(
        'SELECT count(*) FROM wishlists WHERE description IS DISTINCT FROM notes')).scalar_one()
    if mismatches:
        raise RuntimeError('Contract refused: description/notes data differ')
    op.execute('DROP TRIGGER wishlist_sync_notes ON public.wishlists')
    op.execute('DROP FUNCTION public.wishlist_sync_notes()')
    op.drop_column('wishlists', 'description')


def downgrade():
    # Operational rollback does not call this; it only redeploys release B.
    op.add_column('wishlists', sa.Column('description', sa.Text(), nullable=True))
    op.execute('UPDATE wishlists SET description = notes')
    op.execute('''CREATE FUNCTION public.wishlist_sync_notes() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP = 'INSERT' THEN
        IF NEW.description IS NULL THEN NEW.description := NEW.notes;
        ELSE NEW.notes := NEW.description; END IF;
      ELSIF NEW.notes IS DISTINCT FROM OLD.notes
        AND NEW.description IS NOT DISTINCT FROM OLD.description THEN
        NEW.description := NEW.notes;
      ELSE NEW.notes := NEW.description;
      END IF;
      RETURN NEW;
    END $$''')
    op.execute('''CREATE TRIGGER wishlist_sync_notes
      BEFORE INSERT OR UPDATE ON public.wishlists
      FOR EACH ROW EXECUTE FUNCTION public.wishlist_sync_notes()''')
