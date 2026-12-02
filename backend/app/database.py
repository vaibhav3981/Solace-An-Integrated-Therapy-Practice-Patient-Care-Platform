"""
Database connection setup.

Uses SQLite for local development (zero external setup required).
To move to PostgreSQL for production, only this line needs to change:

    SQLALCHEMY_DATABASE_URL = "postgresql://user:password@localhost/mindpath"

Because we use SQLAlchemy's ORM (not raw SQL), every model, query and
router in this project is already Postgres-compatible with no other
code changes required.
"""

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

SQLALCHEMY_DATABASE_URL = os.environ.get(
    "MINDPATH_DATABASE_URL", "sqlite:///./mindpath.db"
)

engine_options = {}
if SQLALCHEMY_DATABASE_URL.startswith("sqlite"):
    engine_options["connect_args"] = {"check_same_thread": False}
if SQLALCHEMY_DATABASE_URL == "sqlite://":
    engine_options["poolclass"] = StaticPool

engine = create_engine(SQLALCHEMY_DATABASE_URL, **engine_options)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    """FastAPI dependency: yields a DB session per-request and closes it after."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
