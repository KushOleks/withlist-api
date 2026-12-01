"""Expand trigger must preserve writes from either adjacent application release."""
import os
from uuid import uuid4

import psycopg2
import pytest
from sqlalchemy.engine import make_url


@pytest.mark.integration
def test_description_and_notes_stay_in_sync():
    url = os.environ['DATABASE_URL']
    assert make_url(url).database.endswith('_test')
    connection = psycopg2.connect(url, connect_timeout=3)
    try:
        with connection.cursor() as cursor:
            cursor.execute('INSERT INTO users(email) VALUES (%s) RETURNING id',
                           (f'{uuid4().hex}@example.com',))
            user_id = cursor.fetchone()[0]
            cursor.execute('INSERT INTO wishlists(user_id,title,description) VALUES (%s,%s,%s) RETURNING id,notes',
                           (user_id, 'Compatibility', 'old API write'))
            wishlist_id, notes = cursor.fetchone()
            assert notes == 'old API write'
            cursor.execute('UPDATE wishlists SET notes=%s WHERE id=%s RETURNING description',
                           ('new API write', wishlist_id))
            assert cursor.fetchone()[0] == 'new API write'
            cursor.execute('UPDATE wishlists SET description=%s WHERE id=%s RETURNING notes',
                           ('rollback old API write', wishlist_id))
            assert cursor.fetchone()[0] == 'rollback old API write'
    finally:
        connection.rollback()
        connection.close()
