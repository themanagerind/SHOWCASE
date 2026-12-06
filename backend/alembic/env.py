import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

import app.models  # noqa: F401  (registers all tables)
from app.core.config import get_settings
from app.db.base import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def include_object(obj, name, type_, reflected, compare_to):
    # PostGIS ships its own tables (spatial_ref_sys etc.); never touch them.
    if type_ == "table" and reflected and compare_to is None:
        return False
    return True


def _url() -> str:
    """Migrations run as the owner login (MIGRATION_DATABASE_URL); the app itself uses the limited
    DATABASE_URL login (audit P6-03). Without MIGRATION_DATABASE_URL (local dev, tests) both are the same."""
    return (config.get_main_option("sqlalchemy.url") or os.environ.get("MIGRATION_DATABASE_URL")
            or get_settings().database_url)


def run_migrations_offline() -> None:
    context.configure(
        url=_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = _url()
    engine = create_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, include_object=include_object)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
