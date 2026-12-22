"""Шаблоны, список страниц и хелперы ссылок (SPEC §8.2, §8.6). Обработчики ошибок и оформление — D2."""

import traceback
from http import HTTPStatus
from pathlib import Path
from urllib.parse import quote, urlencode

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from loguru import logger
from starlette.exceptions import HTTPException as StarletteHTTPException

# Единственный список страниц: пары (путь, подпись). Новая страница добавляет сюда строку.
NAV: list[tuple[str, str]] = [
    ("/", "Главная"),
    ("/list", "Задачи"),
    ("/visualize", "Визуализация"),
    ("/excel", "Экспорт и импорт"),
    ("/generator", "Генератор"),
    ("/import_issues", "Импорт issues"),
    ("/import_log", "Журнал импорта"),
    ("/tg", "Telegram"),
    ("/java", "Java"),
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


# Заголовки страницы ошибки; текст detail приходит из исключения.
ERROR_TITLES = {
    400: "Неверный запрос",
    401: "Нужно войти",
    403: "Нет доступа",
    404: "Страница не найдена",
    405: "Метод не поддерживается",
    413: "Файл слишком большой",
    422: "Проверьте введённые данные",
}
SERVER_ERROR = "Что-то пошло не так. Попробуйте ещё раз позже."
# Стандартные английские фразы Starlette («Not Found») заменяются русскими.
DEFAULT_DETAILS = {
    404: "Такой страницы нет. Проверьте адрес.",
    405: "Это действие здесь недоступно.",
}


def wants_html(request: Request) -> bool:
    """HTML-запрос по SPEC §8.3: браузер просит text/html, fetch и API — нет."""
    return "text/html" in request.headers.get("accept", "")


def error_page(request: Request, status_code: int, detail: str) -> Response:
    title = ERROR_TITLES.get(status_code, "Ошибка")
    return templates.TemplateResponse(
        request,
        "errors/error.html",
        {"status_code": status_code, "title": title, "detail": detail},
        status_code=status_code,
    )


def _detail(exc: StarletteHTTPException) -> object:
    if exc.detail == HTTPStatus(exc.status_code).phrase:
        return DEFAULT_DETAILS.get(exc.status_code, ERROR_TITLES.get(exc.status_code, exc.detail))
    return exc.detail


async def http_error(request: Request, exc: StarletteHTTPException) -> Response:
    detail = _detail(exc)
    if not wants_html(request):
        return JSONResponse({"detail": detail}, exc.status_code, headers=exc.headers)
    if exc.status_code == status.HTTP_401_UNAUTHORIZED:
        path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse(f"/login?next={quote(path, safe='')}", status.HTTP_303_SEE_OTHER)
    text = detail if isinstance(detail, str) else ERROR_TITLES.get(exc.status_code, "Ошибка")
    return error_page(request, exc.status_code, text)


async def validation_error(request: Request, exc: RequestValidationError) -> Response:
    if not wants_html(request):
        # SPEC §8.3: detail — строка. Только имена полей, присланные значения не повторяются.
        names = [str(e["loc"][-1]) for e in exc.errors() if len(e["loc"]) > 1]
        fields = ", ".join(dict.fromkeys(n for n in names if not n.isdigit()))
        detail = f"Проверьте поля: {fields}." if fields else "Проверьте поля формы."
        return JSONResponse({"detail": detail}, status.HTTP_422_UNPROCESSABLE_CONTENT)
    return error_page(request, 422, "Проверьте поля формы и отправьте ещё раз.")


async def server_error(request: Request, exc: Exception) -> Response:
    # Обычный traceback без значений переменных: loguru с diagnose вывел бы их,
    # а там токены и пароли из форм (SPEC §9 B4: токен не логируется).
    trace = "".join(traceback.format_exception(exc))
    logger.error("Необработанная ошибка {} {}\n{}", request.method, request.url.path, trace)
    if not wants_html(request):
        return JSONResponse({"detail": SERVER_ERROR}, status.HTTP_500_INTERNAL_SERVER_ERROR)
    return error_page(request, status.HTTP_500_INTERNAL_SERVER_ERROR, SERVER_ERROR)


def add_error_handlers(app: FastAPI) -> None:
    """Ответы об ошибках по SPEC §8.3: страница для браузера, JSON для остальных."""
    app.add_exception_handler(StarletteHTTPException, http_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(Exception, server_error)
