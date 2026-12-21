import re
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy import select

from app.auth import COOKIE, ensure_default_user
from app.config import settings
from app.models import Todo, User

pytestmark = pytest.mark.anyio

OPEN_CHANGES = {"/login", "/logout", "/token", "/register"}
CHANGE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
TESTER = {"username": "tester", "password": "tester-pass"}
TASK = {"title": "Задача после входа"}


async def created_todos(db_session):
    return (await db_session.scalars(select(Todo))).all()


def api_routes(app):
    """Все ручки: с FastAPI 0.165 в app.routes лежат обёртки подключённых роутеров, а не ручки."""
    return [r for r in iter_route_contexts(app.routes) if isinstance(r.original_route, APIRoute)]


def make_token(claims, key=None):
    return jwt.encode(claims, key or settings.secret_key, algorithm="HS256")


def in_minutes(minutes):
    return datetime.now(UTC) + timedelta(minutes=minutes)


async def login(client, **form):
    return await client.post("/login", data={**TESTER, **form})


async def test_login_keeps_anchor_of_new_task_button(client, user):
    """Спека 039: гость из Telegram возвращается в форму новой задачи."""
    response = await login(client, next="/list#title")
    assert response.status_code == 303
    assert response.headers["location"] == "/list#title"


async def test_login_page_is_public(client):
    response = await client.get("/login", params={"next": "/generator"})
    assert response.status_code == 200
    assert 'name="next" value="/generator"' in response.text


async def test_login_sets_cookie_and_redirects_to_next(client, user):
    response = await login(client, next="/generator")
    assert response.status_code == 303
    assert response.headers["location"] == "/generator"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=")
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert f"Max-Age={settings.access_token_minutes * 60}" in cookie
    assert "Secure" not in cookie


async def test_login_cookie_secure_follows_settings(client, user, monkeypatch):
    monkeypatch.setattr(settings, "cookie_secure", True)
    response = await login(client)
    assert "Secure" in response.headers["set-cookie"]


@pytest.mark.parametrize(
    ("username", "password"), [("tester", "wrong-pass"), ("ghost", "tester-pass"), ("", "")]
)
async def test_login_failure_shows_form_without_cookie(client, user, username, password):
    response = await login(client, username=username, password=password)
    assert response.status_code == 401
    assert "Неверное имя или пароль" in response.text
    assert f'value="{username}"' in response.text
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize("next_url", ["https://evil.com", "//evil.com", "/\\evil.com"])
async def test_login_ignores_external_next(client, user, next_url):
    response = await login(client, next=next_url)
    assert response.headers["location"] == "/list"


async def test_logout_deletes_cookie(auth_client):
    response = await auth_client.post("/logout")
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f'{COOKIE}=""')
    assert "Max-Age=0" in cookie


async def test_token_works_in_authorization_header(client, db_session, user):
    response = await client.post("/token", data=TESTER)
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"  # noqa: S105 — это тип токена из OAuth2, а не пароль
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    created = await client.post("/todos", data=TASK, headers=headers)
    assert created.status_code == 201
    assert [todo.author_id for todo in await created_todos(db_session)] == [user.id]


async def test_token_with_wrong_password(client, user):
    response = await client.post("/token", data={"username": "tester", "password": "nope"})
    assert response.status_code == 401
    assert "access_token" not in response.text


async def test_create_todo_works_after_login(client, db_session, user):
    await login(client)
    response = await client.post("/todos", data=TASK)
    assert response.status_code == 201
    assert [todo.author_id for todo in await created_todos(db_session)] == [user.id]


@pytest.mark.parametrize("case", ["other-key", "expired", "garbage", "no-exp", "no-user"])
async def test_bad_token_is_401(client, db_session, user, case):
    token = {
        "other-key": make_token({"sub": "tester", "exp": in_minutes(5)}, key="x" * 32),
        "expired": make_token({"sub": "tester", "exp": in_minutes(-1)}),
        "garbage": "not-a-jwt",
        "no-exp": make_token({"sub": "tester"}),
        "no-user": make_token({"sub": "ghost", "exp": in_minutes(5)}),
    }[case]
    by_header = await client.post("/todos", data=TASK, headers={"Authorization": f"Bearer {token}"})
    client.cookies.set(COOKIE, token)
    by_cookie = await client.post("/todos", data=TASK)
    assert by_header.status_code == by_cookie.status_code == 401
    assert by_header.headers["www-authenticate"] == "Bearer"
    assert await created_todos(db_session) == []


async def test_every_change_route_requires_login(app, client):
    """SPEC §8.4: ручка изменения без CurrentUser попадётся здесь сама."""
    checked = []
    for route in api_routes(app):
        if route.path in OPEN_CHANGES:
            continue
        for method in sorted(route.methods & CHANGE_METHODS):
            path = re.sub(r"\{[^}]+\}", "1", route.path)
            response = await client.request(method, path, headers={"Accept": "application/json"})
            assert response.status_code == 401, f"{method} {route.path} открыт без входа"
            checked.append(f"{method} {route.path}")
    assert "POST /todos" in checked


async def test_get_pages_are_public(app, client):
    checked = []
    for route in api_routes(app):
        if "GET" in route.methods and "{" not in route.path:
            response = await client.get(route.path)
            assert response.status_code == 200, route.path
            checked.append(route.path)
    assert {"/list", "/generator", "/login"} <= set(checked)


async def test_header_shows_login_state(client, auth_client):
    anonymous = (await client.get("/login")).text
    assert 'href="/login"' in anonymous
    assert "Выйти" not in anonymous
    signed = (await auth_client.get("/login")).text
    assert "tester" in signed
    assert "Выйти" in signed
    assert 'href="/login"' not in signed


async def test_default_user_is_created_once(db_session, client):
    await ensure_default_user(db_session)
    await ensure_default_user(db_session)
    users = (await db_session.scalars(select(User).where(User.username == "user"))).all()
    assert len(users) == 1
    assert users[0].password_hash.startswith("$argon2id$")
    response = await client.post("/login", data={"username": "user", "password": "user"})
    assert response.status_code == 303
