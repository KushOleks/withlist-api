import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
import redis
import main
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from database import get_db
from main import app
from models import User, WishList


@pytest.mark.integration
def test_wishlist_endpoint_reads_real_postgres(monkeypatch):
    # Share the application URL, but refuse any non-test database.
    url = os.environ["DATABASE_URL"]
    parsed = make_url(url)
    assert parsed.get_backend_name() == "postgresql"
    assert parsed.database.endswith("_test"), "Use a dedicated *_test database"
    command.upgrade(Config("alembic.ini"), "head")
    engine = create_engine(url, connect_args={"connect_timeout": 3})
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            session = Session(bind=connection, join_transaction_mode="create_savepoint")
            try:
                user = User(email=f"{uuid4().hex}@example.com", hashed_password="unused")
                session.add(user)
                session.flush()
                wishlist = WishList(title=f"Postgres test {uuid4().hex}", owner=user)
                session.add(wishlist)
                session.flush()
                expected_id, expected_title = wishlist.id, wishlist.title
                # Expunge objects so the endpoint must issue an actual SQL SELECT.
                session.expunge_all()

                def test_database():
                    yield session

                app.dependency_overrides[get_db] = test_database
                client = TestClient(app)
                try:
                    response = client.get(f"/wishlists/{expected_id}")
                    assert response.status_code == 200
                    assert response.json()["id"] == expected_id
                    assert response.json()["title"] == expected_title
                    # Redis outage must not break DB-backed listing or authenticated writes.
                    def unavailable(*args, **kwargs):
                        raise redis.ConnectionError("unavailable")
                    monkeypatch.setattr(main.redis_client, "get", unavailable)
                    monkeypatch.setattr(main.redis_client, "setex", unavailable)
                    monkeypatch.setattr(main.redis_client, "delete", unavailable)
                    listing = client.get("/wishlists")
                    assert listing.status_code == 200
                    assert any(row["id"] == expected_id for row in listing.json())
                    app.dependency_overrides[main.get_current_user] = lambda: session.get(User, user.id)
                    created = client.post("/wishlists", json={"title": "No cache", "description": "fallback"})
                    assert created.status_code == 200
                    assert created.json()["title"] == "No cache"
                    assert session.scalar(select(WishList.title).where(
                        WishList.id == expected_id
                    )) == expected_title
                finally:
                    client.close()
            finally:
                app.dependency_overrides.clear()
                session.close()
                transaction.rollback()
    finally:
        engine.dispose()
