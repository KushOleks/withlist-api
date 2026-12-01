"""Final schema must support adjacent release B without the old SQL column."""
import os
from uuid import uuid4

import psycopg2
import pytest
from sqlalchemy.engine import make_url


@pytest.mark.integration
def test_contract_preserves_notes_without_legacy_column():
    url = os.environ['DATABASE_URL']
    assert make_url(url).database.endswith('_test')
    connection = psycopg2.connect(url, connect_timeout=3)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='wishlists' AND column_name IN ('description','notes') ORDER BY column_name")
            assert cursor.fetchall() == [('notes',)]
            cursor.execute('SELECT version_num FROM alembic_version')
            assert cursor.fetchone()[0] == 'lab06_contract_notes'
            cursor.execute('INSERT INTO users(email) VALUES (%s) RETURNING id',
                           (f'{uuid4().hex}@example.com',))
            user_id = cursor.fetchone()[0]
            cursor.execute('INSERT INTO wishlists(user_id,title,notes) VALUES (%s,%s,%s) RETURNING notes',
                           (user_id, 'Compatibility', 'release B compatible write'))
            assert cursor.fetchone()[0] == 'release B compatible write'
    finally:
        connection.rollback()
        connection.close()
