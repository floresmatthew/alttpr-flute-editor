"""Alembic's entry point. The app runs migrations itself at startup (data/db.py, init_schema),
handing over its own connection; the alembic command line (server/alembic.ini) uses DATABASE_URL."""
import os

from alembic import context
from sqlalchemy import create_engine

from data.db import normalize_db_url
from data.models import Base

config = context.config


def run(connection):
    # render_as_batch: SQLite cannot alter a table in place, so its changes are made by copying the table.
    context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


conn = config.attributes.get("connection")
if conn is not None:
    run(conn)
else:
    url = config.get_main_option("sqlalchemy.url") or os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("Set DATABASE_URL to the database to migrate.")
    engine = create_engine(normalize_db_url(url))
    with engine.begin() as c:
        run(c)
