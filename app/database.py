"""Synchronous SQLAlchemy connection for the FastAPI application.

The application uses the dedicated MySQL account in DATABASE_URL. Root is
rejected deliberately; provision the account with scripts/create_mysql_app_user.py.
"""

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


if not settings.database_url:
    raise RuntimeError("DATABASE_URL is required; configure the GUARDIAN-X MySQL app account.")

url = make_url(settings.database_url)
if url.drivername not in ("mysql", "mysql+pymysql"):
    raise RuntimeError("DATABASE_URL must use mysql+pymysql://...")
if url.username and url.username.lower() in {"root", "administrator"}:
    raise RuntimeError("DATABASE_URL must use the dedicated least-privilege app user, not root.")
if url.database != "guardian_x":
    raise RuntimeError("DATABASE_URL must select the guardian_x database.")
if url.drivername == "mysql":
    url = url.set(drivername="mysql+pymysql")

engine = create_engine(
    url,
    pool_pre_ping=True,
    pool_recycle=1800,
    connect_args={"charset": "utf8mb4"},
)

if settings.app_timezone != "Asia/Karachi":
    raise RuntimeError("APP_TIMEZONE must be Asia/Karachi for this prototype.")

# Persist and retrieve database timestamps in UTC. Presentation code converts
# them to Asia/Karachi for the dashboard.
MYSQL_TIMEZONE_OFFSET = "+00:00"


@event.listens_for(engine, "connect")
def _set_mysql_timezone(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute(f"SET time_zone = '{MYSQL_TIMEZONE_OFFSET}'")
    cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()
