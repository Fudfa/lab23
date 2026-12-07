"""Сценарий E6: обход всех ссылок подвала без ошибок в консоли, 375 px без горизонтальной прокрутки (D2)."""

import pytest

pytestmark = pytest.mark.e2e


def test_footer_links_open_without_console_errors(page, base_url):
    from playwright.sync_api import expect

    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(f"pageerror: {error}"))
    page.on(
        "console",
        lambda message: message.type == "error" and errors.append(f"console: {message.text}"),
    )

    page.goto(f"{base_url}/")
    footer = page.get_by_role("contentinfo")
    hrefs = [link.get_attribute("href") for link in footer.get_by_role("link").all()]
    assert hrefs, "в подвале нет ссылок"

    for href in hrefs:
        response = page.goto(f"{base_url}{href}")
        assert response is not None
        assert response.status == 200, href
        expect(page.get_by_role("contentinfo")).to_be_visible()

    assert not errors, errors


def test_narrow_screen_has_no_horizontal_scroll_and_keyboard_skip_link(page, base_url):
    from playwright.sync_api import expect

    page.set_viewport_size({"width": 375, "height": 800})
    page.goto(f"{base_url}/list")

    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert overflow <= 0

    page.keyboard.press("Tab")
    skip = page.get_by_role("link", name="К содержимому")
    expect(skip).to_be_focused()
    expect(page.get_by_text("Меню")).to_be_visible()
