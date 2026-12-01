"""Shared application/migration configuration; never log connection credentials."""
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import declarative_base, sessionmaker

load_dotenv(override=False)

DATABASE_URL = os.getenv("DATABASE_URL") or URL.create(
    "postgresql", username=os.getenv("DB_USER"), password=os.getenv("DB_PASSWORD"),
    host=os.getenv("DB_HOST", "localhost"), port=int(os.getenv("DB_PORT", "5432")),
    database=os.getenv("DB_NAME"), query={"sslmode": os.getenv("DB_SSLMODE", "require")},
)
# Bound client-side budget: workers * (pool_size + max_overflow) * replicas.
engine = create_engine(
    DATABASE_URL, pool_size=int(os.getenv("DB_POOL_SIZE", "3")),
    max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "2")),
    pool_timeout=10, pool_pre_ping=True, connect_args={"connect_timeout": 10},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
