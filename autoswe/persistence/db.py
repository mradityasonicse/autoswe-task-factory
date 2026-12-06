from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from ..config import config


class Base(DeclarativeBase):
    pass


_engine_cache: dict[str, Engine] = {}
_sessionmaker_cache: dict[str, sessionmaker] = {}


def get_engine(database_url: Optional[str] = None) -> Engine:
    url = database_url or config.database_url
    if url in _engine_cache:
        return _engine_cache[url]

    connect_args = {}
    if url.startswith("sqlite:///"):
        db_file = Path(url.replace("sqlite:///", "", 1))
        db_file.parent.mkdir(parents=True, exist_ok=True)
        connect_args = {"check_same_thread": False}
    elif url.startswith("sqlite://"):
        connect_args = {"check_same_thread": False}

    engine = create_engine(url, connect_args=connect_args, future=True)
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, connection_record) -> None:  # type: ignore[no-untyped-def]
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    _engine_cache[url] = engine
    return engine


def SessionLocal(database_url: Optional[str] = None) -> Session:
    url = database_url or config.database_url
    if url not in _sessionmaker_cache:
        _sessionmaker_cache[url] = sessionmaker(bind=get_engine(url), autoflush=False, autocommit=False, expire_on_commit=False)
    return _sessionmaker_cache[url]()


def init_db(database_url: Optional[str] = None) -> Engine:
    from . import models  # noqa: F401
    engine = get_engine(database_url)
    Base.metadata.create_all(bind=engine)
    return engine


@contextmanager
def get_session(database_url: Optional[str] = None) -> Iterator[Session]:
    session = SessionLocal(database_url)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
