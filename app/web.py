"""Шаблоны, список страниц и хелперы ссылок (SPEC §8.2, §8.6). Обработчики ошибок и оформление — D2."""

from pathlib import Path
from urllib.parse import urlencode

from fastapi import Request
from fastapi.templating import Jinja2Templates

# Единственный список страниц: пары (путь, подпись). Новая страница добавляет сюда строку.
NAV: list[tuple[str, str]] = [
    ("/", "Главная"),
    ("/list", "Задачи"),
    ("/visualize", "Визуализация"),
    ("/excel", "Экспорт и импорт"),
    ("/generator", "Генератор"),
    ("/import_issues", "Импорт issues"),
    ("/import_log", "Журнал импорта"),
]


def url_with(request: Request, **changes: object) -> str:
    """Текущий путь и параметры запроса, где changes заменяют одноимённые: None убирает параметр, список повторяет его."""
    params = [
        (key, value) for key, value in request.query_params.multi_items() if key not in changes
    ]
    for key, value in changes.items():
        if value is None:
            continue
        values = value if isinstance(value, list | tuple) else [value]
        params += [(key, str(item)) for item in values]
    query = urlencode(params)
    return f"{request.url.path}?{query}" if query else request.url.path


def safe_next(value: str | None, default: str = "/list") -> str:
    """Только относительный путь, иначе default: так закрыт открытый редирект."""
    # Управляющие символы браузер выбрасывает из URL, и «/\t/evil.com» стал бы «//evil.com».
    if (
        value
        and value.startswith("/")
        and not value.startswith("//")
        and "\\" not in value
        and value.isprintable()
    ):
        return value
    return default


def _user(request: Request) -> dict[str, str | None]:
    """Переменная user в шаблонах: имя вошедшего или None (SPEC §8.4)."""
    from app.auth import cookie_username  # noqa: PLC0415 — auth импортирует web, импорт здесь разрывает цикл

    return {"user": cookie_username(request)}


templates = Jinja2Templates(
    directory=Path(__file__).parent / "templates", context_processors=[_user]
)
templates.env.globals.update(NAV=NAV, url_with=url_with)
