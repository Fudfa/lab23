from pathlib import Path

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Настройки из окружения (SPEC §13.2), единственный источник конфигурации."""

    database_url: str
    secret_key: str
    access_token_minutes: int = 1440
    cookie_secure: bool = False
    data_dir: Path = Path("/data")


settings = Settings()
