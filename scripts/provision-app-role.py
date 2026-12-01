"""Run once as migration owner after upgrade head. Password comes only from env."""
import os
import psycopg2
from psycopg2 import sql

with psycopg2.connect(os.environ["MIGRATION_DATABASE_URL"], connect_timeout=15) as connection:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = 'wishlist_app'")
        if cursor.fetchone():
            raise SystemExit("wishlist_app exists; refusing to rotate its password implicitly")
        cursor.execute("CREATE ROLE wishlist_app LOGIN PASSWORD %s", (os.environ["APP_DB_PASSWORD"],))
        cursor.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO wishlist_app").format(
            sql.Identifier(connection.info.dbname)))
        cursor.execute("GRANT USAGE ON SCHEMA public TO wishlist_app")
        cursor.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON users, wishlists, wish_items, wish_item_statuses TO wishlist_app")
        cursor.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO wishlist_app")
        cursor.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO wishlist_app")
        cursor.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO wishlist_app")
print("Created wishlist_app with data permissions; no schema ownership or DDL grant")
