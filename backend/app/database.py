import os
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DB_FILE = Path(__file__).resolve().parent.parent / 'd2c_food.db'
DEFAULT_DATABASE_URL = f'sqlite:///{DB_FILE.as_posix()}'


def resolve_database_url(database_url: str | None = None) -> str:
    url = (database_url if database_url is not None else os.environ.get('DATABASE_URL')) or DEFAULT_DATABASE_URL
    test_mode = os.environ.get('D2C_TEST_MODE') == '1' or os.environ.get('DELIVERY_PROVIDER_MODE') == 'MOCK_TEST'
    if test_mode:
        normalized = url.lower().replace('\\', '/')
        if 'd2c_food.db' in normalized and ':memory:' not in normalized:
            raise RuntimeError('Refusing to connect to real d2c_food.db while in test mode')
    return url


def _build_engine_and_session(database_url: str | None = None):
    url = resolve_database_url(database_url)
    connect_args = {'check_same_thread': False} if url.startswith('sqlite') else {}
    eng = create_engine(url, connect_args=connect_args)
    sess = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)
    return url, eng, sess


DATABASE_URL, engine, SessionLocal = _build_engine_and_session()


def configure_database(database_url: str | None = None) -> None:
    """Reconfigure module-level engine and SessionLocal (e.g. for isolated tests)."""
    global DATABASE_URL, engine, SessionLocal
    engine.dispose()
    DATABASE_URL, engine, SessionLocal = _build_engine_and_session(database_url)


class Base(DeclarativeBase):
    pass


def get_db():
    with SessionLocal() as db:
        yield db
