import re
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.routing import APIRoute
from sqlalchemy import select

from app.auth import COOKIE, CurrentUser, ensure_default_user
from app.config import settings
from app.models import User

pytest_plugins = ["tests.stand_a"]
pytestmark = pytest.mark.anyio

OPEN_CHANGES = {"/login", "/logout", "/token", "/register"}
CHANGE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
TESTER = {"username": "tester", "password": "tester-pass"}


@pytest.fixture
def whoami(app):
    """Ручка за CurrentUser для проверки входа: ручек изменения из C1 в ветке ещё нет."""

    @app.post("/test-whoami")
    async def whoami(user: CurrentUser) -> dict[str, str]:
        return {"username": user.username}


def make_token(claims, key=None):
    return jwt.encode(claims, key or settings.secret_key, algorithm="HS256")


def in_minutes(minutes):
    return datetime.now(UTC) + timedelta(minutes=minutes)


async def login(client, **form):
    return await client.post("/login", data={**TESTER, **form})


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


async def test_token_works_in_authorization_header(client, user, whoami):
    response = await client.post("/token", data=TESTER)
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"  # noqa: S105 — это тип токена из OAuth2, а не пароль
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    me = await client.post("/test-whoami", headers=headers)
    assert me.status_code == 200
    assert me.json() == {"username": "tester"}


async def test_token_with_wrong_password(client, user):
    response = await client.post("/token", data={"username": "tester", "password": "nope"})
    assert response.status_code == 401
    assert "access_token" not in response.text


async def test_cookie_after_login_works(client, user, whoami):
    await login(client)
    response = await client.post("/test-whoami")
    assert response.json() == {"username": "tester"}


@pytest.mark.parametrize("case", ["other-key", "expired", "garbage", "no-exp", "no-user"])
async def test_bad_token_is_401(client, user, whoami, case):
    token = {
        "other-key": make_token({"sub": "tester", "exp": in_minutes(5)}, key="x" * 32),
        "expired": make_token({"sub": "tester", "exp": in_minutes(-1)}),
        "garbage": "not-a-jwt",
        "no-exp": make_token({"sub": "tester"}),
        "no-user": make_token({"sub": "ghost", "exp": in_minutes(5)}),
    }[case]
    by_header = await client.post("/test-whoami", headers={"Authorization": f"Bearer {token}"})
    client.cookies.set(COOKIE, token)
    by_cookie = await client.post("/test-whoami")
    assert by_header.status_code == by_cookie.status_code == 401
    assert by_header.headers["www-authenticate"] == "Bearer"


async def test_every_change_route_requires_login(app, client, whoami):
    """SPEC §8.4: ручка изменения без CurrentUser попадётся здесь сама."""
    checked = []
    for route in app.routes:
        if not isinstance(route, APIRoute) or route.path in OPEN_CHANGES:
            continue
        for method in sorted(route.methods & CHANGE_METHODS):
            path = re.sub(r"\{[^}]+\}", "1", route.path)
            response = await client.request(method, path, headers={"Accept": "application/json"})
            assert response.status_code == 401, f"{method} {route.path} открыт без входа"
            checked.append(f"{method} {route.path}")
    assert "POST /test-whoami" in checked


async def test_get_pages_are_public(app, client):
    for route in app.routes:
        if isinstance(route, APIRoute) and "GET" in route.methods and "{" not in route.path:
            response = await client.get(route.path)
            assert response.status_code == 200, route.path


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
