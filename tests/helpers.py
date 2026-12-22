"""Хелперы тестов: файлы для загрузок. Библиотеки импортируются внутри функций, их ставят задачи B2 и D3."""

import io
from collections.abc import Sequence


def make_xlsx(rows: Sequence[Sequence[object]], columns: Sequence[str] | None = None) -> bytes:
    if columns is None:
        from app.excel import EXCEL_COLUMNS

        columns = EXCEL_COLUMNS
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(list(columns))
    for row in rows:
        sheet.append(list(row))
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def make_png(size: tuple[int, int] = (8, 8), color: tuple[int, int, int] = (255, 0, 0)) -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def ensure_separate_database(test_url: str, working_url: str | None) -> None:
    """Отклонить рабочую БД как цель тестов: сравниваются только имена баз, без паролей в тексте."""
    from sqlalchemy import make_url

    if working_url and make_url(test_url).database == make_url(working_url).database:
        name = make_url(test_url).database
        raise ValueError(f"TEST_DATABASE_URL указывает на рабочую БД «{name}»: задайте отдельную")
