"""Экспорт и импорт задач в Excel, журнал импортов (SPEC §9 B2, B3)."""

import secrets
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Annotated

import anyio
import pandas as pd
from fastapi import APIRouter, File, HTTPException, Request, UploadFile, status
from fastapi import Path as PathParam
from fastapi.responses import FileResponse, HTMLResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from app.auth import CurrentUser
from app.config import settings
from app.db import SessionDep
from app.models import DETAILS_MAX, TITLE_MAX, ImportLog, Source, Tag, Todo
from app.web import templates

EXCEL_COLUMNS = (
    "id",
    "title",
    "details",
    "completed",
    "tag",
    "created_at",
    "closed_at",
)
EXCEL_DATETIME_FORMAT = "yyyy-mm-dd hh:mm:ss"
# Ширина в символах: заголовок, текст и даты целиком (F — created_at, G — closed_at).
EXCEL_WIDTHS = {"B": 40, "C": 40, "D": 11, "E": 10, "F": 21, "G": 21}
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_XLSX_SIZE = 5 * 1024 * 1024
MAX_IMPORT_ROWS = 10_000
MAX_SHOWN_ERRORS = 50
LogId = Annotated[int, PathParam(ge=1, le=2147483647)]
LOG_FILE_NOT_FOUND = "Файл импорта не найден"

router = APIRouter()


@dataclass(frozen=True)
class ParsedTodo:
    title: str
    details: str
    completed: bool
    tag: Tag
    created_at: datetime
    closed_at: datetime | None


@dataclass(frozen=True)
class CellError:
    row: int
    column: str
    message: str


class ImportValidationError(Exception):
    def __init__(self, errors: list[CellError]) -> None:
        self.errors = errors
        super().__init__("; ".join(error.message for error in errors))


def _excel_datetime(value: datetime | None) -> datetime | None:
    """Перевести дату в naive UTC, который поддерживает Excel."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def _build_export(todos: list[Todo]) -> bytes:
    rows = [
        {
            "id": todo.id,
            "title": todo.title,
            "details": todo.details,
            "completed": todo.completed,
            "tag": todo.tag.value,
            "created_at": _excel_datetime(todo.created_at),
            "closed_at": _excel_datetime(todo.closed_at),
        }
        for todo in todos
    ]
    frame = pd.DataFrame(rows, columns=EXCEL_COLUMNS)
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl", datetime_format=EXCEL_DATETIME_FORMAT) as writer:
        frame.to_excel(writer, index=False)
        sheet = writer.sheets["Sheet1"]
        # Без ширины Excel показывает в узкой колонке даты «####».
        for letter, width in EXCEL_WIDTHS.items():
            sheet.column_dimensions[letter].width = width
    return output.getvalue()


def _blank(value: object) -> bool:
    if value is None or value is pd.NaT:
        return True
    if isinstance(value, str):
        return not value.strip()
    return bool(pd.isna(value))


def _text(value: object) -> str:
    return "" if _blank(value) else str(value).strip()


def _boolean(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float) and not isinstance(value, bool) and value in (0, 1):
        return bool(value)
    normalized = _text(value).casefold()
    if normalized in {"true", "да", "1"}:
        return True
    if normalized in {"false", "нет", "0"}:
        return False
    raise ValueError("нужно TRUE/FALSE, 1/0, true/false или да/нет")


def _datetime(value: object, *, default: datetime | None = None) -> datetime:
    if _blank(value):
        if default is not None:
            return default
        raise ValueError("дата обязательна")
    try:
        parsed = pd.Timestamp(value).to_pydatetime()
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("нужна корректная дата") from error
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _read_import(content: bytes) -> pd.DataFrame:
    try:
        return pd.read_excel(BytesIO(content), dtype=object, engine="openpyxl")
    except Exception as error:
        # openpyxl и pandas выбрасывают разные исключения для повреждённых zip/XML.
        raise ImportValidationError(
            [CellError(0, "file", "не удалось открыть файл Excel")]
        ) from error


def _parse_import(  # noqa: PLR0912, PLR0915 — правила семи колонок проверяются вместе
    content: bytes, imported_at: datetime
) -> list[ParsedTodo]:
    frame = _read_import(content)
    actual = [str(column) for column in frame.columns]
    expected = set(EXCEL_COLUMNS)
    if len(actual) != len(set(actual)) or set(actual) != expected:
        missing = sorted(expected - set(actual))
        extra = sorted(set(actual) - expected)
        parts = [f"ожидаются колонки: {', '.join(EXCEL_COLUMNS)}"]
        if missing:
            parts.append(f"нет: {', '.join(missing)}")
        if extra:
            parts.append(f"лишние: {', '.join(extra)}")
        if len(actual) != len(set(actual)):
            parts.append("названия колонок не должны повторяться")
        raise ImportValidationError([CellError(1, "columns", "; ".join(parts))])
    if frame.empty:
        raise ImportValidationError([CellError(2, "file", "в файле нет строк данных")])
    if len(frame.index) > MAX_IMPORT_ROWS:
        raise ImportValidationError(
            [CellError(MAX_IMPORT_ROWS + 2, "file", f"не больше {MAX_IMPORT_ROWS} строк")]
        )

    parsed: list[ParsedTodo] = []
    errors: list[CellError] = []
    for offset, record in frame.iterrows():
        row_number = int(offset) + 2
        title = _text(record["title"])
        details = _text(record["details"])
        if not title:
            errors.append(CellError(row_number, "title", "заголовок обязателен"))
        elif len(title) > TITLE_MAX:
            errors.append(CellError(row_number, "title", f"не больше {TITLE_MAX} символов"))
        if len(details) > DETAILS_MAX:
            errors.append(CellError(row_number, "details", f"не больше {DETAILS_MAX} символов"))

        try:
            completed = _boolean(record["completed"])
        except ValueError as error:
            errors.append(CellError(row_number, "completed", str(error)))
            completed = False

        tag_text = _text(record["tag"]).casefold()
        try:
            tag = Tag(tag_text) if tag_text else Tag.PLANS
        except ValueError:
            errors.append(CellError(row_number, "tag", "нужно: учёба, личное или планы"))
            tag = Tag.PLANS

        try:
            created_at = _datetime(record["created_at"], default=imported_at)
        except ValueError as error:
            errors.append(CellError(row_number, "created_at", str(error)))
            created_at = imported_at

        closed_at: datetime | None = None
        if completed:
            try:
                closed_at = _datetime(record["closed_at"])
            except ValueError as error:
                errors.append(CellError(row_number, "closed_at", str(error)))
            if closed_at is not None and closed_at < created_at:
                errors.append(CellError(row_number, "closed_at", "не может быть раньше created_at"))
        elif not _blank(record["closed_at"]):
            errors.append(
                CellError(row_number, "closed_at", "у невыполненной задачи дата должна быть пустой")
            )

        parsed.append(ParsedTodo(title, details, completed, tag, created_at, closed_at))
    if errors:
        raise ImportValidationError(errors)
    return parsed


def _error_context(errors: list[CellError]) -> dict[str, object]:
    return {
        "errors": errors[:MAX_SHOWN_ERRORS],
        "remaining": max(0, len(errors) - MAX_SHOWN_ERRORS),
    }


async def _remove_if_exists(path: anyio.Path) -> None:
    with suppress(FileNotFoundError):
        await path.unlink()


@router.get("/excel", response_class=HTMLResponse)
async def excel_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "excel/index.html")


@router.get("/excel/export.xlsx")
async def export_excel(session: SessionDep) -> Response:
    todos = list((await session.scalars(select(Todo).order_by(Todo.id))).all())
    content = await run_in_threadpool(_build_export, todos)
    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return Response(
        content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="todos-{timestamp}.xlsx"'},
    )


@router.post("/excel/import", response_class=HTMLResponse)
async def import_excel(
    request: Request,
    session: SessionDep,
    user: CurrentUser,
    file: Annotated[UploadFile | None, File()] = None,
) -> HTMLResponse:
    if file is None:
        context = _error_context([CellError(0, "file", "выберите файл Excel")])
        return templates.TemplateResponse(
            request,
            "excel/result.html",
            context,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    filename = file.filename or ""
    if Path(filename).suffix.casefold() != ".xlsx":
        context = _error_context([CellError(0, "file", "нужен файл с расширением .xlsx")])
        return templates.TemplateResponse(
            request,
            "excel/result.html",
            context,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    content = await file.read(MAX_XLSX_SIZE + 1)
    await file.close()
    if len(content) > MAX_XLSX_SIZE:
        context = _error_context([CellError(0, "file", "Файл больше 5 МБ — выберите файл меньше")])
        return templates.TemplateResponse(
            request,
            "excel/result.html",
            context,
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        )

    imported_at = datetime.now(UTC)
    try:
        rows = await run_in_threadpool(_parse_import, content, imported_at)
    except ImportValidationError as error:
        return templates.TemplateResponse(
            request,
            "excel/result.html",
            _error_context(error.errors),
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    imports_dir = anyio.Path(settings.data_dir, "imports")
    await imports_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{imported_at:%Y%m%dT%H%M%SZ}_{secrets.token_hex(4)}.xlsx"
    stored_path = imports_dir / stored_name
    await stored_path.write_bytes(content)
    session.add_all(
        [
            Todo(
                title=row.title,
                details=row.details,
                completed=row.completed,
                tag=row.tag,
                source=Source.EXPORTED,
                created_at=row.created_at,
                closed_at=row.closed_at,
                author_id=user.id,
            )
            for row in rows
        ]
    )
    session.add(
        ImportLog(
            filename=filename[:255],
            stored_name=stored_name,
            rows=len(rows),
            imported_at=imported_at,
            user_id=user.id,
        )
    )
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        await _remove_if_exists(stored_path)
        raise
    return templates.TemplateResponse(request, "excel/result.html", {"imported": len(rows)})


@router.get("/import_log", response_class=HTMLResponse)
async def import_log_page(request: Request, session: SessionDep) -> HTMLResponse:
    query = (
        select(ImportLog)
        .options(selectinload(ImportLog.user))
        .order_by(ImportLog.imported_at.desc(), ImportLog.id.desc())
    )
    logs = list((await session.scalars(query)).all())
    return templates.TemplateResponse(request, "import_log/index.html", {"logs": logs})


@router.get("/import_log/{log_id}/file")
async def import_log_file(log_id: LogId, session: SessionDep) -> Response:
    log = await session.get(ImportLog, log_id)
    if log is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, LOG_FILE_NOT_FOUND)
    imports_dir = await run_in_threadpool(Path(settings.data_dir, "imports").resolve, False)
    candidate = await run_in_threadpool((imports_dir / log.stored_name).resolve, False)
    if candidate.parent != imports_dir or not await anyio.Path(candidate).is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, LOG_FILE_NOT_FOUND)
    return FileResponse(
        candidate,
        media_type=XLSX_MEDIA_TYPE,
        filename=log.filename,
    )
