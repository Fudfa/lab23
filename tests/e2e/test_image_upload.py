"""Сценарий E5 (D3): загрузка картинки, уведомление о дубликате и список задач с такой же картинкой."""

import re
import secrets
import struct
import zlib
from uuid import uuid4

import pytest

pytestmark = pytest.mark.e2e


def png_pixel(rgb: bytes) -> bytes:
    """PNG 1×1 без Pillow: в e2e-образе его нет. Цвет случайный — картинка новая в каждом прогоне."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\x00" + rgb)
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")
    )


def log_in(page, base_url):
    page.goto(f"{base_url}/login?next=/list")
    page.get_by_label("Имя пользователя").fill("user")
    page.get_by_label("Пароль").fill("user")
    page.get_by_role("button", name="Войти").click()


def open_new_todo(page, base_url, title) -> int:
    from playwright.sync_api import expect

    # Задача создаётся запросом с cookie этой страницы: форма списка сама перезагружает страницу.
    created = page.request.post(
        f"{base_url}/todos", form={"title": title}, headers={"Accept": "application/json"}
    )
    assert created.status == 201, created.text()
    page.goto(f"{base_url}/list?limit=100")
    row = page.get_by_role("listitem").filter(has_text=title)
    expect(row).to_be_visible()
    row.get_by_role("link", name="Изменить").click()
    match = re.search(r"/todos/(\d+)", page.url)
    assert match, page.url
    return int(match.group(1))


def upload(page, picture: bytes):
    page.get_by_label(re.compile("Загрузить картинку")).set_input_files(
        {"name": "pixel.png", "mimeType": "image/png", "buffer": picture}
    )
    page.get_by_role("button", name="Загрузить", exact=True).click()


def test_upload_and_duplicate_notice(page, base_url):
    from playwright.sync_api import expect

    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    picture = png_pixel(secrets.token_bytes(3))
    run = uuid4().hex[:8]

    log_in(page, base_url)
    first_title = f"E5 первая {run}"
    first_id = open_new_todo(page, base_url, first_title)
    upload(page, picture)
    expect(page.get_by_role("img", name=f"Картинка задачи „{first_title}“")).to_be_visible()

    second_title = f"E5 вторая {run}"
    second_id = open_new_todo(page, base_url, second_title)
    upload(page, picture)
    expect(page.get_by_role("img", name=f"Картинка задачи „{second_title}“")).to_be_visible()
    notice = page.get_by_role("status").filter(has_text="Такая картинка уже есть в задачах")
    expect(notice).to_be_visible()

    notice.get_by_role("link", name=f"#{first_id}").click()
    expect(page).to_have_url(re.compile(rf"/todos/{first_id}$"))
    expect(page.get_by_role("img", name=f"Картинка задачи „{first_title}“")).to_be_visible()

    # Без параметра dup в адресе информация о дубликате не пропадает: она читается из БД.
    page.goto(f"{base_url}/todos/{second_id}")
    same = page.get_by_role("status").filter(has_text="Такая же картинка есть в других задачах")
    expect(same).to_be_visible()
    same.get_by_role("link", name=f"#{first_id}").click()
    expect(page).to_have_url(re.compile(rf"/todos/{first_id}$"))
    assert not errors, errors


def test_keyboard_focus_on_unselected_thumbnail_is_visible(page, base_url):
    from playwright.sync_api import expect

    run = uuid4().hex[:8]
    log_in(page, base_url)
    open_new_todo(page, base_url, f"E5 фокус с картинкой {run}")
    upload(page, png_pixel(secrets.token_bytes(3)))

    open_new_todo(page, base_url, f"E5 фокус без картинки {run}")
    page.get_by_role("button", name="Загрузить", exact=True).focus()
    page.keyboard.press("Tab")

    focused = page.locator(".thumb input:focus-visible")
    expect(focused).to_have_count(1)
    expect(focused).not_to_be_checked()
    ring = focused.evaluate("input => getComputedStyle(input.nextElementSibling).boxShadow")
    assert ring != "none", ring
