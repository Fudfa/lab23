"""Общий layout и ответы об ошибках (SPEC §8.3, §8.6, задача D2)."""

import re

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.web import NAV

pytestmark = pytest.mark.anyio

HTML = {"Accept": "text/html"}
JSON = {"Accept": "application/json"}


def footer(html: str) -> str:
    match = re.search(r'<footer class="site-footer">(.*?)</footer>', html, re.S)
    assert match, "на странице нет подвала"
    return match.group(1)


@pytest.mark.parametrize(("path", "label"), NAV)
async def test_every_nav_page_has_full_footer(client, path, label):
    response = await client.get(path, headers=HTML)

    assert response.status_code == 200
    links = footer(response.text)
    for nav_path, nav_label in NAV:
        assert f'href="{nav_path}"' in links
        assert nav_label in links
    header = response.text.split('<footer class="site-footer">')[0]
    assert f'href="{path}" aria-current="page"' in header


async def test_layout_includes_styles_scripts_and_skip_link(client):
    html = (await client.get("/list", headers=HTML)).text

    assert "/static/css/tokens.css" in html
    assert "/static/css/app.css" in html
    assert "/static/js/app.js" in html
    assert "telegram-web-app.js" in html
    assert 'class="skip-link" href="#content"' in html
    assert 'id="notices" aria-live="polite"' in html
    assert '<html lang="ru">' in html


@pytest.mark.parametrize("asset", ["css/tokens.css", "css/app.css", "js/app.js"])
async def test_static_assets_are_served(client, asset):
    response = await client.get(f"/static/{asset}")

    assert response.status_code == 200
    assert response.text.strip()


async def test_header_shows_login_for_anonymous_and_name_for_user(client, auth_client, user):
    anonymous = (await client.get("/list", headers=HTML)).text
    signed_in = (await auth_client.get("/list", headers=HTML)).text

    assert 'href="/login"' in anonymous
    assert "Выйти" not in anonymous
    assert user.username in signed_in
    assert "Выйти" in signed_in


async def test_not_found_html_page(client):
    response = await client.get("/no-such-page", headers=HTML)

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("text/html")
    assert "Страница не найдена" in response.text
    assert "Not Found" not in response.text
    footer(response.text)


async def test_not_found_json(client):
    response = await client.get("/no-such-page", headers=JSON)

    assert response.status_code == 404
    assert response.json() == {"detail": "Такой страницы нет. Проверьте адрес."}


async def test_unauthorized_html_redirects_to_login_with_next(client, db_session):
    response = await client.post("/todos?page=2", data={"title": "x"}, headers=HTML)

    assert response.status_code == 303
    assert response.headers["location"] == "/login?next=%2Ftodos%3Fpage%3D2"


async def test_unauthorized_fetch_gets_json_401(client):
    response = await client.post("/todos", data={"title": "x"}, headers=JSON)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {"detail": "Нужно войти"}


async def test_http_error_detail_is_shown_on_page(client):
    response = await client.get("/todos/999999", headers=HTML)

    assert response.status_code == 404
    assert "Задача не найдена" in response.text


async def test_validation_error_html_page_and_json(client):
    page = await client.get("/list?limit=0", headers=HTML)
    api = await client.get("/list?limit=0", headers=JSON)

    assert page.status_code == 422
    assert "Проверьте поля формы" in page.text
    assert api.status_code == 422
    assert api.json() == {"detail": "Проверьте поля: limit."}


async def test_server_error_html_and_json(app):
    async def boom() -> None:
        raise RuntimeError("секрет из трассировки")

    async def teapot() -> None:
        raise HTTPException(418, detail={"code": "teapot"})

    app.add_api_route("/boom", boom)
    app.add_api_route("/teapot", teapot)
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        page = await http.get("/boom", headers=HTML)
        api = await http.get("/boom", headers=JSON)
        odd = await http.get("/teapot", headers=HTML)

    assert page.status_code == 500
    assert "Что-то пошло не так" in page.text
    assert "секрет из трассировки" not in page.text
    assert api.status_code == 500
    assert api.json() == {"detail": "Что-то пошло не так. Попробуйте ещё раз позже."}
    assert odd.status_code == 418
    assert "Ошибка" in odd.text
