from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings


def engine_options(settings: Settings) -> dict[str, Any]:
    """Optiunile pentru create_engine.

    SQLite (dezvoltare, teste) nu are pool de conexiuni. Pentru PostgreSQL pool-ul implicit
    (5 + 10, timeout 30 s) se epuiza sub sarcina si cererile primeau HTTP 500 (IP-78).
    """
    if settings.database_url.startswith("sqlite"):
        return {"connect_args": {"check_same_thread": False}}
    return {
        "pool_size": settings.db_pool_size,
        "max_overflow": settings.db_max_overflow,
        "pool_timeout": settings.db_pool_timeout,
        "pool_recycle": settings.db_pool_recycle,
        # conexiunile moarte (restart Postgres) sunt inlocuite inainte de folosire
        "pool_pre_ping": True,
    }


settings = get_settings()
engine = create_engine(settings.database_url, **engine_options(settings))
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
