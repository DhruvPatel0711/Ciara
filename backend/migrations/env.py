from alembic import context
from sqlalchemy import engine_from_config, pool

from ciara.config import settings
from ciara.db import Base

config = context.config
config.set_main_option("sqlalchemy.url", config.get_main_option("sqlalchemy.url") or settings.metadata_url)
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(url=config.get_main_option("sqlalchemy.url"), target_metadata=target_metadata,
                      literal_binds=True, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = config.attributes.get("connection") or engine_from_config(
        config.get_section(config.config_ini_section, {}), prefix="sqlalchemy.", poolclass=pool.NullPool)
    if hasattr(connectable, "connect"):
        with connectable.connect() as connection:
            migrate(connection)
    else:
        migrate(connectable)


def migrate(connection) -> None:
    # render_as_batch: SQLite cannot ALTER most columns in place, so Alembic copies the table instead
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
