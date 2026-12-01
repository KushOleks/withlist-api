"""Expand wishlist description into notes with compatibility for the previous API."""
from alembic import op
import sqlalchemy as sa

revision = 'lab06_expand_notes'
down_revision = '097b917cc3f3'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('wishlists', sa.Column('notes', sa.Text(), nullable=True))
    op.execute('UPDATE wishlists SET notes = description')
    # Both old and new application releases may write during a rolling deploy or rollback.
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


def downgrade():
    op.execute('DROP TRIGGER wishlist_sync_notes ON public.wishlists')
    op.execute('DROP FUNCTION public.wishlist_sync_notes()')
    op.drop_column('wishlists', 'notes')
