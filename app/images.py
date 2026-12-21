"""Картинки задач: загрузка, хранение по sha256, дубликаты и выбор загруженных (SPEC §9 D3)."""

import hashlib
import re
import uuid
from io import BytesIO
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

import anyio
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse, RedirectResponse, Response
from PIL import Image, UnidentifiedImageError
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.auth import CurrentUser
from app.config import settings
from app.db import SessionDep
from app.models import Todo
from app.todos import TodoId, find_todo
from app.web import safe_next, templates

router = APIRouter()

MAX_BYTES = 5 * 1024 * 1024
FORMATS = {"PNG": "png", "JPEG": "jpg", "GIF": "gif", "WEBP": "webp"}
NAME = re.compile(r"^[0-9a-f]{64}\.(png|jpg|gif|webp)$")
DUP_LIMIT = 10
DUP_PART = re.compile(r"[0-9]{1,10}")
INT32_MAX = 2_147_483_647
TOO_BIG = "Файл больше 5 МБ — выберите файл меньше."
NOT_IMAGE = "Нужна картинка PNG, JPEG, GIF или WEBP."
BAD_NAME = "Неверное имя картинки."
MISSING = "Картинка не найдена."


def uploads_dir() -> Path:
    """Каталог берётся в момент вызова: тесты подменяют settings.data_dir."""
    return Path(settings.data_dir) / "uploads"


def image_extension(data: bytes) -> str:
    """Расширение по содержимому, а не по имени файла; иначе ValueError."""
    try:
        with Image.open(BytesIO(data)) as image:
            image.verify()
            kind = image.format
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise ValueError(NOT_IMAGE) from exc
    if kind not in FORMATS:
        raise ValueError(NOT_IMAGE)
    return FORMATS[kind]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


async def store(data: bytes, name: str) -> None:
    """Пишет файл атомарно: временный файл и rename, чтобы не оставить половину картинки."""
    target = anyio.Path(uploads_dir(), name)
    if await target.exists():
        return
    await target.parent.mkdir(parents=True, exist_ok=True)
    temporary = anyio.Path(uploads_dir(), f".{name}.{uuid.uuid4().hex}.tmp")
    await temporary.write_bytes(data)
    await temporary.replace(target)


async def duplicates(session: SessionDep, name: str, todo_id: int) -> list[int]:
    query = (
        select(Todo.id)
        .where(Todo.image == name, Todo.id != todo_id)
        .order_by(Todo.id)
        .limit(DUP_LIMIT)
    )
    return list(await session.scalars(query))


def back_to_todo(todo_id: int, next_url: str, dup: list[int] | None = None) -> RedirectResponse:
    url = f"/todos/{todo_id}?next={quote(next_url, safe='')}"
    if dup:
        url += "&dup=" + ",".join(map(str, dup))
    return RedirectResponse(url, status.HTTP_303_SEE_OTHER)


def failure(request: Request, todo_id: int, next_url: str, code: int, text: str) -> Response:
    return templates.TemplateResponse(
        request,
        "images/result.html",
        {"todo_id": todo_id, "next_url": next_url, "error": text},
        status_code=code,
    )


@router.post("/todos/{todo_id}/image")
async def upload_image(
    request: Request,
    session: SessionDep,
    user: CurrentUser,
    todo_id: TodoId,
    file: Annotated[UploadFile | None, File()] = None,
    next_url: Annotated[str, Form(alias="next")] = "/list",
) -> Response:
    todo = await find_todo(session, todo_id)
    next_url = safe_next(next_url)
    if file is None:
        return failure(request, todo_id, next_url, 422, NOT_IMAGE)
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        return failure(request, todo_id, next_url, 413, TOO_BIG)
    try:
        extension = await run_in_threadpool(image_extension, data)
    except ValueError as exc:
        return failure(request, todo_id, next_url, 422, str(exc))
    name = f"{await run_in_threadpool(sha256, data)}.{extension}"
    await store(data, name)
    todo.image = name
    await session.commit()
    return back_to_todo(todo_id, next_url, await duplicates(session, name, todo_id))


@router.post("/todos/{todo_id}/image/select")
async def select_image(
    request: Request,
    session: SessionDep,
    user: CurrentUser,
    todo_id: TodoId,
    image: Annotated[str, Form()] = "",
    next_url: Annotated[str, Form(alias="next")] = "/list",
) -> Response:
    todo = await find_todo(session, todo_id)
    next_url = safe_next(next_url)
    if not NAME.fullmatch(image):
        return failure(request, todo_id, next_url, 422, BAD_NAME)
    if not await anyio.Path(uploads_dir(), image).is_file():
        return failure(request, todo_id, next_url, 422, MISSING)
    todo.image = image
    await session.commit()
    return back_to_todo(todo_id, next_url)


@router.get("/uploads/{name}")
async def uploaded_file(name: str) -> FileResponse:
    path = uploads_dir() / name
    if not NAME.fullmatch(name) or not await anyio.Path(path).is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, MISSING)
    return FileResponse(path)


def _list_uploads() -> list[str]:
    folder = uploads_dir()
    if not folder.is_dir():
        return []
    files = [path for path in folder.iterdir() if NAME.fullmatch(path.name)]
    files.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    return [path.name for path in files]


async def uploaded_images() -> list[str]:
    """Имена загруженных картинок, новые сверху; для сетки выбора на странице задачи."""
    # Обход каталога и stat блокируют, поэтому — в пуле потоков, а не в рендере шаблона.
    return await run_in_threadpool(_list_uploads)


def dup_ids(request: Request) -> list[int]:
    """ID из параметра dup: только ASCII-цифры в диапазоне int32, не больше DUP_LIMIT."""
    # str.isdigit() пропускает «²» и «١», на которых int() падает.
    raw = request.query_params.get("dup", "")
    ids = [int(part) for part in raw.split(",") if DUP_PART.fullmatch(part)]
    return [id_ for id_ in ids if 1 <= id_ <= INT32_MAX][:DUP_LIMIT]


templates.env.globals.update(dup_ids=dup_ids)
