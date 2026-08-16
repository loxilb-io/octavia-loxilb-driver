# octavia_loxilb_driver/db/migrations/env.py
"""Alembic env.py sharing Octavia's DB connection via oslo.db enginefacade."""

from logging.config import fileConfig

from alembic import context
from oslo_config import cfg
from oslo_db.sqlalchemy import enginefacade
from sqlalchemy import pool

from octavia_loxilb_driver.db import models  # registers metadata

# Alembic Config object; alembic.ini provides logging only —
# the DB connection string comes from oslo_config [database] connection.
config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = models.metadata

CONF = cfg.CONF

# MUST NOT be "alembic_version" — that table is owned by Octavia core.
# Using a custom name prevents collision with Octavia's own migration tracking.
# RESEARCH Pitfall 3: this constant MUST appear in BOTH run_migrations_offline()
# AND run_migrations_online() — referenced once here so a grep finds it in one place.
VERSION_TABLE = "loxilb_alembic_version"


def _get_url() -> str:
    """Return DB URL from AlembicConfig sqlalchemy.url if set, else oslo.config.

    When tests pass sqlalchemy.url via AlembicConfig.set_main_option the
    oslo.config [database] group is not registered; in production, the URL comes
    from CONF.database.connection loaded by prepare_service().
    """
    url = config.get_main_option("sqlalchemy.url")
    if url:
        return url
    return str(CONF.database.connection)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode — emit SQL to stdout.

    version_table=VERSION_TABLE is passed here AND in run_migrations_online()
    per RESEARCH Pitfall 3 (forgetting one of the two calls corrupts Octavia's
    own alembic_version table).
    """
    url = _get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        version_table=VERSION_TABLE,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode — execute against live DB.

    If sqlalchemy.url is set in the AlembicConfig (test mode), create a plain
    engine from that URL. In production, use oslo.db enginefacade so we share
    the same connection pool Octavia uses.
    version_table=VERSION_TABLE is passed here AND in run_migrations_offline()
    per RESEARCH Pitfall 3.
    """
    url = config.get_main_option("sqlalchemy.url")
    if url:
        # Test mode: plain engine from the explicit URL (avoids oslo.config dep).
        from sqlalchemy import create_engine

        engine = create_engine(url, poolclass=pool.NullPool)
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                version_table=VERSION_TABLE,
            )
            with context.begin_transaction():
                context.run_migrations()
        return

    # Production mode: oslo.db enginefacade shares the connection pool.
    facade = enginefacade.transaction_context()
    facade.configure(connection=CONF.database.connection)
    engine = facade.writer.get_engine()

    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            version_table=VERSION_TABLE,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
