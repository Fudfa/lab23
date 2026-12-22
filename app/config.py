from pathlib import Path

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Настройки из окружения (SPEC §13.2), единственный источник конфигурации."""

    database_url: str
    secret_key: str
    access_token_minutes: int = 1440
    cookie_secure: bool = False
    data_dir: Path = Path("/data")
    # Telegram (D4): пустые значения допустимы, без профиля tg бот не запускается.
    bot_token: str = ""
    webapp_url: str = ""
    # Java-приложение (ЛР3, спека 045)
    java_app_url: str = "http://java-app:8080"


settings = Settings()
