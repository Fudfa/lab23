import pytest
from sqlalchemy import func, select

from app.auth import COOKIE, decode_username
from app.models import User

pytestmark = pytest.mark.anyio

GOOD = {"username": "new_user", "password": "secret-pass", "password2": "secret-pass"}


async def register(client, changes=None):
    return await client.post("/register", data={**GOOD, **(changes or {})})


async def count_users(db_session):
    return await db_session.scalar(select(func.count()).select_from(User))


async def test_register_page_is_public_and_linked_in_header(client):
    response = await client.get("/register", params={"next": "/generator"})
    assert response.status_code == 200
    assert 'name="password2"' in response.text
    assert 'name="next" value="/generator"' in response.text
    assert 'href="/register"' in (await client.get("/login")).text


async def test_register_creates_user_and_signs_in(client, db_session):
    response = await register(client)
    assert response.status_code == 303
    assert response.headers["location"] == "/list"
    user = await db_session.scalar(select(User).where(User.username == "new_user"))
    assert user.password_hash.startswith("$argon2id$")
    assert decode_username(client.cookies[COOKIE]) == "new_user"
    page = (await client.get("/register")).text
    assert "new_user" in page
    assert "Выйти" in page


@pytest.mark.parametrize(
    ("next_url", "location"), [("/generator", "/generator"), ("//evil.com", "/list")]
)
async def test_register_redirects_to_safe_next(client, next_url, location):
    response = await register(client, {"next": next_url})
    assert response.headers["location"] == location


async def test_register_taken_name_is_409(client, db_session, user):
    before = await count_users(db_session)
    response = await register(client, {"username": user.username})
    assert response.status_code == 409
    assert "Имя уже занято" in response.text
    assert "set-cookie" not in response.headers
    assert await count_users(db_session) == before


@pytest.mark.parametrize("username", ["abc", "a" * 32, "user_42"])
async def test_register_accepts_boundary_names(client, username):
    assert (await register(client, {"username": username})).status_code == 303


@pytest.mark.parametrize(
    "username", ["ab", "a" * 33, "Abc", "a-b", "имя", "abc\n", "", "new user", " user_1", "user_1 "]
)
async def test_register_rejects_bad_names(client, db_session, username):
    response = await register(client, {"username": username})
    assert response.status_code == 422
    assert "от 3 до 32 символов" in response.text
    assert "без пробелов" in response.text
    assert await count_users(db_session) == 0


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"password": "7-chars", "password2": "7-chars"}, "не короче 8 символов"),
        ({"password2": "other-pass"}, "Пароли не совпадают"),
    ],
)
async def test_register_rejects_bad_passwords(client, db_session, changes, error):
    response = await register(client, changes)
    assert response.status_code == 422
    assert error in response.text
    assert await count_users(db_session) == 0


async def test_register_accepts_8_char_password(client):
    response = await register(client, {"password": "8-chars!", "password2": "8-chars!"})
    assert response.status_code == 303


def row_of(html, title):
    """Строка списка /list с этим заголовком."""
    return next(row for row in html.split('<li class="todo">')[1:] if title in row)


async def test_author_is_shown_in_list_and_on_todo_page(auth_client, todo_factory):
    created = await auth_client.post("/todos", data={"title": "Своя задача"})
    orphan = await todo_factory(title="Задача без автора")
    listing = (await auth_client.get("/list")).text
    assert "автор tester" in row_of(listing, "Своя задача")
    assert "автор —" in row_of(listing, "Задача без автора")
    assert "Автор: tester" in (await auth_client.get(created.headers["location"])).text
    assert "Автор: —" in (await auth_client.get(f"/todos/{orphan.id}")).text


async def test_register_shows_all_errors_and_keeps_name(client):
    response = await register(client, {"username": "x", "password": "short", "password2": "other"})
    assert response.status_code == 422
    for error in ("от 3 до 32 символов", "не короче 8 символов", "Пароли не совпадают"):
        assert error in response.text
    assert 'value="x"' in response.text
