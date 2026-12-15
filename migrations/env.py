from logging.config import fileConfig
from pathlib import Path
import os

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import engine_from_config, pool
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
config = context.config
database_url = (os.getenv("ALEMBIC_DATABASE_URL") or os.getenv("MYSQL_ADMIN_URL") or os.getenv("DATABASE_URL", "")).strip()
if not database_url:
    raise RuntimeError("DATABASE_URL is required for Alembic migrations.")
url = make_url(database_url)
if url.drivername == "mysql":
    url = url.set(drivername="mysql+pymysql")
if url.drivername != "mysql+pymysql" or url.database != "guardian_x":
    raise RuntimeError("DATABASE_URL must be mysql+pymysql://.../guardian_x")
config.set_main_option("sqlalchemy.url", url.render_as_string(hide_password=False))
from app.models import Base

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        connection.exec_driver_sql("SET time_zone = '+00:00'")
        connection.commit()
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
