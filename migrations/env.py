import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool
from sqlalchemy.schema import SchemaItem

import evebs.core.models  # noqa: F401
from evebs.core.config import Config
from evebs.core.db import db

alembic_config = context.config

if alembic_config.config_file_name is not None:
    fileConfig(alembic_config.config_file_name)

db_url = os.environ.get('ALEMBIC_DB_URL', Config.SQLALCHEMY_DATABASE_URI)
alembic_config.set_main_option('sqlalchemy.url', db_url)

target_metadata = db.metadata


def include_object(
    obj: SchemaItem, name: str, type_: str, reflected: bool, compare_to: SchemaItem | None,
) -> bool:
    """Keep view-backed ORM models out of generated table migrations.

    Args:
        obj: Schema object under comparison.
        name: Object name supplied by Alembic.
        type_: Alembic object category, such as table or column.
        reflected: Whether the schema object came from the database.
        compare_to: Matching object from the other side of the comparison.

    Returns:
        Whether Alembic should compare this object during autogeneration.
    """
    if type_ == 'table':
        table = db.metadata.tables.get(name)
        if table is not None and table.info.get('is_view'):
            return False
    return True


def run_migrations_offline() -> None:
    """Generate migration SQL without opening a database connection."""
    url = alembic_config.get_main_option('sqlalchemy.url')
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={'paramstyle': 'named'},
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migration operations in a transaction on the configured database."""
    connectable = engine_from_config(
        alembic_config.get_section(alembic_config.config_ini_section, {}),
        prefix='sqlalchemy.',
        poolclass=pool.NullPool,
        connect_args=Config.DATABASE_CONNECT_ARGS,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=include_object,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
