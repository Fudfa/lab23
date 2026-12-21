"""Mini app внутри Telegram (спека 028): поддельный telegram-web-app.js, сеть не нужна."""

import json
import re
from uuid import uuid4

import pytest

pytestmark = pytest.mark.e2e

SDK = "https://telegram.org/js/telegram-web-app.js"
USER = {
    "id": 42,
    "first_name": "Ада",
    "last_name": "Лавлейс",
    "username": "ada",
    "language_code": "ru",
    "is_premium": True,
}


def fake_sdk(version: str) -> str:
    """Telegram.WebApp, который пишет вызовы в sessionStorage: они переживают переход."""
    return f"""
    (() => {{
      const log = (name) => (...args) => {{
        const calls = JSON.parse(sessionStorage.getItem("tg-calls") || "[]");
        calls.push([name, ...args.filter((arg) => typeof arg !== "function")]);
        sessionStorage.setItem("tg-calls", JSON.stringify(calls));
      }};
      const parts = (v) => v.split(".").map(Number);
      const atLeast = (v) => {{
        const [a, b] = [parts({json.dumps(version)}), parts(v)];
        for (let i = 0; i < Math.max(a.length, b.length); i++) {{
          if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) > (b[i] || 0);
        }}
        return true;
      }};
      window.Telegram = {{ WebApp: {{
        initData: "user=fake&hash=fake",
        initDataUnsafe: {{ user: {json.dumps(USER)} }},
        version: {json.dumps(version)},
        platform: "ios",
        isVersionAtLeast: atLeast,
        ready: log("ready"),
        expand: log("expand"),
        setHeaderColor: log("setHeaderColor"),
        setBackgroundColor: log("setBackgroundColor"),
        disableVerticalSwipes: log("disableVerticalSwipes"),
        setBottomBarColor: log("setBottomBarColor"),
        BackButton: {{ show: log("BackButton.show"), hide: log("BackButton.hide"), onClick: log("BackButton.onClick") }},
        HapticFeedback: {{
          selectionChanged: log("selectionChanged"),
          notificationOccurred: log("notificationOccurred"),
        }},
      }} }};
    }})();
    """


@pytest.fixture
def errors(page) -> list[str]:
    found: list[str] = []
    page.on("pageerror", lambda error: found.append(str(error)))
    page.on("console", lambda m: found.append(m.text) if m.type == "error" else None)
    return found


def telegram(page, version: str = "8.0") -> None:
    page.set_viewport_size({"width": 375, "height": 812})
    page.route(
        SDK, lambda route: route.fulfill(body=fake_sdk(version), content_type="text/javascript")
    )


def calls(page) -> list[list]:
    return page.evaluate('JSON.parse(sessionStorage.getItem("tg-calls") || "[]")')


def names(page) -> list[str]:
    return [call[0] for call in calls(page)]


def login(page, base_url: str) -> None:
    response = page.request.post(f"{base_url}/login", form={"username": "user", "password": "user"})
    assert response.ok


def test_tabs_replace_menu_inside_telegram(page, base_url, errors):
    from playwright.sync_api import expect

    telegram(page)
    page.goto(f"{base_url}/list")

    expect(page.locator("html")).to_have_class(re.compile(r"\btg\b"))
    tabbar = page.get_by_role("navigation", name="Разделы mini app")
    expect(tabbar).to_be_visible()
    expect(page.locator(".nav-menu")).to_be_hidden()
    expect(tabbar.get_by_role("link", name="Задачи")).to_have_attribute("aria-current", "page")
    for name in (
        "ready",
        "expand",
        "disableVerticalSwipes",
        "setBottomBarColor",
        "BackButton.hide",
    ):
        assert name in names(page)
    assert "BackButton.show" not in names(page)

    tabbar.get_by_text("Ещё").click()
    expect(tabbar.get_by_role("link", name="Генератор")).to_be_visible()

    tabbar.get_by_role("link", name="Сводка").click()
    expect(page).to_have_url(f"{base_url}/visualize")
    assert "selectionChanged" in names(page)
    assert errors == []


def test_back_button_and_haptic_on_done(page, base_url, errors):
    from playwright.sync_api import expect

    telegram(page)
    login(page, base_url)
    title = f"TG {uuid4().hex[:10]}"
    created = page.request.post(f"{base_url}/todos", form={"title": title, "tag": "учёба"})
    assert created.status == 201

    page.goto(base_url + created.headers["location"])
    assert "BackButton.onClick" in names(page)
    assert "BackButton.show" in names(page)

    page.goto(f"{base_url}/list")
    row = page.locator("li.todo", has_text=title)
    row.get_by_role("button", name="Выполнено").click()
    expect(row.get_by_role("button", name="Не выполнено")).to_be_visible()
    assert ["notificationOccurred", "success"] in calls(page)

    page.request.delete(base_url + created.headers["location"])
    assert errors == []


def test_new_task_link_focuses_title(page, base_url, errors):
    from playwright.sync_api import expect

    telegram(page)
    login(page, base_url)
    page.goto(f"{base_url}/list#title")

    expect(page.get_by_label("Заголовок")).to_be_focused()
    assert errors == []


def test_new_task_link_sends_guest_to_login_and_back(page, base_url, errors):
    from playwright.sync_api import expect

    telegram(page)
    page.goto(f"{base_url}/list#title")

    expect(page).to_have_url(f"{base_url}/login?next=%2Flist%23title")
    page.get_by_label("Имя пользователя").fill("user")
    page.get_by_label("Пароль").fill("user")
    page.get_by_role("button", name="Войти").click()

    expect(page).to_have_url(f"{base_url}/list#title")
    expect(page.get_by_label("Заголовок")).to_be_focused()
    assert errors == []


def test_profile_card_shows_user(page, base_url, errors):
    from playwright.sync_api import expect

    telegram(page)
    page.goto(f"{base_url}/tg")

    expect(page.locator("#tg-outside")).to_be_hidden()
    expect(page.locator("#tg-name")).to_have_text("Ада Лавлейс")
    expect(page.locator("#tg-handle")).to_have_text("@ada")
    expect(page.locator("#tg-initials")).to_have_text("АЛ")
    expect(page.locator("#tg-photo")).to_be_hidden()
    expect(page.locator("#tg-platform")).to_have_text("ios")
    expect(page.locator("#tg-premium")).to_have_text("да")
    assert errors == []


def test_old_client_skips_new_features(page, base_url, errors):
    telegram(page, version="6.0")
    page.goto(f"{base_url}/list")

    assert names(page) == ["ready", "expand"]
    assert errors == []


def test_outside_telegram_site_is_unchanged(page, base_url, errors):
    from playwright.sync_api import expect

    page.route(SDK, lambda route: route.fulfill(body="", content_type="text/javascript"))
    page.goto(f"{base_url}/list")

    expect(page.locator("html")).not_to_have_class(re.compile(r"\btg\b"))
    expect(page.get_by_role("navigation", name="Разделы mini app")).to_be_hidden()
    assert errors == []
