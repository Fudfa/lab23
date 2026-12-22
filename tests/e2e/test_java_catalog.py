"""Сценарий java-app (спека 045): каталог Java-приложения по страницам и добавление товара."""

from pathlib import Path
from uuid import uuid4

import pytest

pytestmark = pytest.mark.e2e


@pytest.mark.parametrize("width", [1280, 375])
def test_java_catalog(page, base_url: str, tmp_path: Path, width: int) -> None:
    from playwright.sync_api import expect

    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "console", lambda message: errors.append(message.text) if message.type == "error" else None
    )
    page.set_viewport_size({"width": width, "height": 900})

    page.goto(f"{base_url}/java?limit=5")
    rows = page.locator("tbody tr")
    expect(rows).to_have_count(5)
    expect(page.get_by_text("Страница 1 из")).to_be_visible()
    page.screenshot(path=tmp_path / f"java-guest-{width}.png", full_page=True)

    page.get_by_role("link", name="Войдите").click()
    page.get_by_label("Имя пользователя").fill("user")
    page.get_by_label("Пароль").fill("user")
    page.get_by_role("button", name="Войти").click()
    expect(page).to_have_url(f"{base_url}/java?limit=5")

    name = f"E2E товар {uuid4().hex[:8]}"
    page.get_by_label("Название").fill(name)
    page.get_by_label("Цена, ₽").fill("99.90")
    page.get_by_label("Срок годности, секунд").fill("3600")
    page.get_by_role("button", name="Добавить товар").click()
    expect(rows.first).to_contain_text(name)
    expect(rows.first).to_contain_text("99.90")
    expect(rows.first).to_contain_text("1 ч")
    page.screenshot(path=tmp_path / f"java-{width}.png", full_page=True)

    page.get_by_role("link", name="Вперёд").click()
    expect(page).to_have_url(f"{base_url}/java?limit=5&page=2")
    expect(page.get_by_text(name)).to_have_count(0)

    page.get_by_label("Показывать по").select_option("20")
    expect(page).to_have_url(f"{base_url}/java?page=1&limit=20")
    expect(rows.first).to_contain_text(name)

    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert overflow <= 0
    assert not errors, errors
