"""Хелперы тестов: файлы для загрузок. Библиотеки импортируются внутри функций, их ставят задачи B2 и D3."""

import io
from collections.abc import Sequence


def make_xlsx(rows: Sequence[Sequence[object]], columns: Sequence[str] | None = None) -> bytes:
    # уточнение: EXCEL_COLUMNS появится в B2; пока заголовок задаётся явно, без значения по умолчанию
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    if columns is not None:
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
