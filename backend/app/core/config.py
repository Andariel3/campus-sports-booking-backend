from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings read from environment variables or backend/.env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./campus_sports_booking.db"
    cors_origins: list[str] = ["http://localhost:8200", "http://localhost:8280"]

    # notificari pe email (IP-18). Fara SMTP_HOST emailurile doar se scriu in log (dezvoltare).
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "Campus Sports USV <no-reply@usv.ro>"
    smtp_starttls: bool = True
    # adresa aplicatiei din linkurile din email
    app_url: str = "http://localhost:8080"

    # in .env se pune un secret adevarat, valoarea de aici e doar pentru dezvoltare
    jwt_secret: str = "dev-secret-doar-pentru-dezvoltare-locala"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60

    # pool-ul de conexiuni PostgreSQL (IP-78). Endpoint-urile sincrone ruleaza in threadpool-ul
    # FastAPI (40 de fire), deci pool-ul trebuie sa le poata servi pe toate fara sa astepte 30 s.
    db_pool_size: int = 20
    db_max_overflow: int = 20
    db_pool_timeout: int = 10
    db_pool_recycle: int = 1800


@lru_cache
def get_settings() -> Settings:
    return Settings()
