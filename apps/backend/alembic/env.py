from alembic import context
from sqlalchemy import text

import app.models  # noqa: F401  (register all tables)
from app.core.config import get_settings
from app.core.db import Base, engine

target_metadata = Base.metadata


def run_migrations_online():
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.commit()
        context.configure(connection=conn, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
