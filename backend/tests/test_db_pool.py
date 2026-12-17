"""IP-78: pool-ul de conexiuni pentru PostgreSQL e configurat explicit."""

from app.core.config import Settings
from app.db.session import engine_options


def test_sqlite_has_no_pool_options():
    options = engine_options(Settings(database_url="sqlite:///./test.db"))

    assert options == {"connect_args": {"check_same_thread": False}}


def test_postgres_pool_covers_the_threadpool():
    options = engine_options(
        Settings(database_url="postgresql+psycopg://u:p@db:5432/campus", _env_file=None)
    )

    # threadpool-ul FastAPI are 40 de fire: pool_size + max_overflow trebuie sa le acopere
    assert options["pool_size"] + options["max_overflow"] >= 40
    assert options["pool_timeout"] <= 10
    assert options["pool_pre_ping"] is True


def test_pool_size_from_environment(monkeypatch):
    monkeypatch.setenv("DB_POOL_SIZE", "30")
    monkeypatch.setenv("DB_MAX_OVERFLOW", "5")

    options = engine_options(
        Settings(database_url="postgresql+psycopg://u:p@db:5432/campus", _env_file=None)
    )

    assert (options["pool_size"], options["max_overflow"]) == (30, 5)
