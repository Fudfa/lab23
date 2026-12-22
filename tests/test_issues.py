from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import func, select

from app import issues
from app.models import Source, Tag, Todo

pytestmark = pytest.mark.anyio

TOKEN = "test-token"  # noqa: S105 — фиктивное значение для MockTransport


def gitlab_issue(iid=1, **changes):
    issue = {
        "iid": iid,
        "title": f"Issue {iid}",
        "description": "Описание",
        "created_at": "2026-11-20T10:00:00Z",
        "updated_at": "2026-11-21T11:00:00Z",
        "closed_at": None,
        "state": "opened",
    }
    issue.update(changes)
    return issue


def mock_client(app, handler):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def override():
        yield client

    app.dependency_overrides[issues.get_gitlab_client] = override
    return client


async def post_import(auth_client, url="https://gitlab.com/group/project", token=TOKEN):
    return await auth_client.post(
        "/import_issues",
        data={"url": url, "token": token},
        headers={"Accept": "text/html"},
    )


async def count_todos(db_session):
    return await db_session.scalar(select(func.count()).select_from(Todo))


async def test_imports_two_pages_and_maps_fields(app, auth_client, db_session, user):
    requests = []

    def handler(request):
        requests.append(request)
        if not request.url.path.endswith("/issues"):
            return httpx.Response(404)
        page = request.url.params["page"]
        if page == "1":
            payload = [gitlab_issue(i) for i in range(1, 101)]
            return httpx.Response(200, json=payload, headers={"X-Next-Page": "2"})
        payload = [
            gitlab_issue(
                i,
                state="closed",
                description="x" * 6000,
                closed_at=None,
            )
            for i in range(101, 151)
        ]
        return httpx.Response(200, json=payload, headers={"X-Next-Page": ""})

    client = mock_client(app, handler)
    try:
        response = await post_import(auth_client)
    finally:
        await client.aclose()
    todos = list((await db_session.scalars(select(Todo).order_by(Todo.id))).all())

    assert response.status_code == 200
    assert "Импортировано 150 задач" in response.text
    assert len(todos) == 150
    assert all(todo.source == Source.ISSUES for todo in todos)
    assert all(todo.tag == Tag.PLANS for todo in todos)
    assert all(todo.author_id == user.id for todo in todos)
    assert todos[0].created_at == datetime(2026, 11, 20, 10, tzinfo=UTC)
    assert todos[-1].completed is True
    assert todos[-1].closed_at == datetime(2026, 11, 21, 11, tzinfo=UTC)
    assert len(todos[-1].details) == 5000
    assert todos[-1].details.endswith("…")
    issue_requests = [item for item in requests if item.url.path.endswith("/issues")]
    assert len(issue_requests) == 2
    assert "PRIVATE-TOKEN" not in requests[0].headers
    assert issue_requests[0].headers["PRIVATE-TOKEN"] == TOKEN
    assert issue_requests[0].url.raw_path.split(b"?", 1)[0].endswith(b"/group%2Fproject/issues")
    assert issue_requests[0].url.params["per_page"] == "100"
    assert issue_requests[0].url.params["order_by"] == "created_at"
    assert issue_requests[0].url.params["sort"] == "asc"
    task_list = await auth_client.get("/list?limit=100")
    assert "Issue 150" in task_list.text
    assert "автор tester" in task_list.text
    assert ">issues<" in task_list.text


@pytest.mark.parametrize(
    ("code", "message"),
    [
        (401, "Нет доступа: проверьте токен"),
        (403, "Нет доступа: проверьте токен"),
        (404, "Проект не найден"),
        (500, "GitLab ответил 500"),
    ],
)
async def test_gitlab_http_errors_are_atomic(app, auth_client, db_session, code, message):
    client = mock_client(app, lambda _request: httpx.Response(code))
    try:
        response = await post_import(auth_client)
    finally:
        await client.aclose()

    assert response.status_code == 422
    assert message in response.text
    assert await count_todos(db_session) == 0
    assert TOKEN not in response.text


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("ftp://gitlab.com/group/project", "http:// или https://"),
        ("https://gitlab.com", "нет пути проекта"),
        ("https:///group/project", "http:// или https://"),
        ("https://user:pass@gitlab.com/group/project", "http:// или https://"),
        ("мой проект/vm", "Неверный URL проекта"),
        ("gitlab.com:abc/group/project", "Неверный URL проекта"),
    ],
)
async def test_rejects_invalid_project_url(auth_client, url, message):
    response = await post_import(auth_client, url=url)

    assert response.status_code == 422
    assert message in response.text
    assert TOKEN not in response.text


async def test_timeout_is_reported_without_token(app, auth_client, db_session):
    def handler(request):
        raise httpx.TimeoutException("slow", request=request)

    client = mock_client(app, handler)
    try:
        response = await post_import(auth_client)
    finally:
        await client.aclose()

    assert response.status_code == 422
    assert "GitLab недоступен" in response.text
    assert TOKEN not in response.text
    assert await count_todos(db_session) == 0


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(200, text="<html>"), "Неожиданный ответ GitLab"),
        (httpx.Response(200, json={"issues": []}), "Неожиданный ответ GitLab"),
        (
            httpx.Response(200, json=[], headers={"X-Next-Page": "wrong"}),
            "Неожиданный ответ GitLab",
        ),
    ],
)
async def test_rejects_unexpected_response(app, auth_client, response, message):
    client = mock_client(app, lambda _request: response)
    try:
        result = await post_import(auth_client)
    finally:
        await client.aclose()

    assert result.status_code == 422
    assert message in result.text


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"title": ""}, "пустой title"),
        ({"title": "x" * 501}, "title длиннее 500"),
        ({"description": 42}, "description должна быть строкой"),
        ({"created_at": "not-date"}, "неверная дата"),
        ({"created_at": "2026-11-20T10:00:00"}, "часовой пояс"),
        (
            {
                "state": "closed",
                "created_at": "2026-11-21T10:00:00Z",
                "closed_at": "2026-11-20T10:00:00Z",
            },
            "раньше created_at",
        ),
    ],
)
async def test_invalid_issue_rejects_whole_import(app, auth_client, db_session, changes, message):
    payload = [gitlab_issue(1), gitlab_issue(2, **changes)]
    client = mock_client(app, lambda _request: httpx.Response(200, json=payload))
    try:
        response = await post_import(auth_client)
    finally:
        await client.aclose()

    assert response.status_code == 422
    assert message in response.text
    assert await count_todos(db_session) == 0


@pytest.mark.parametrize("token", ["", "wrong-token", " "])
async def test_public_project_imports_with_any_token(app, auth_client, db_session, token):
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/issues"):
            return httpx.Response(200, json=[gitlab_issue()])
        return httpx.Response(
            200, json={"visibility": "public", "path_with_namespace": "group/project"}
        )

    client = mock_client(app, handler)
    try:
        response = await post_import(auth_client, token=token)
    finally:
        await client.aclose()

    assert response.status_code == 200
    assert "Импортировано 1 задач" in response.text
    assert await count_todos(db_session) == 1
    assert requests[0].url.raw_path == b"/api/v4/projects/group%2Fproject"
    assert "PRIVATE-TOKEN" not in requests[0].headers
    assert requests[1].url.path.endswith("/issues")
    assert "PRIVATE-TOKEN" not in requests[1].headers


async def test_url_without_scheme_is_read_as_https(app, auth_client, db_session):
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/issues"):
            return httpx.Response(200, json=[gitlab_issue()])
        return httpx.Response(200, json={"visibility": "public"})

    client = mock_client(app, handler)
    try:
        response = await post_import(auth_client, url=" gitlab.com/anetto-/vm ", token="")
    finally:
        await client.aclose()

    assert response.status_code == 200
    assert await count_todos(db_session) == 1
    assert str(requests[0].url) == "https://gitlab.com/api/v4/projects/anetto-%2Fvm"


@pytest.mark.parametrize(
    ("code", "message"),
    [(401, "Проект закрыт: укажите токен"), (403, "Проект закрыт: укажите токен")],
)
async def test_private_project_without_token_adds_nothing(
    app, auth_client, db_session, code, message
):
    client = mock_client(app, lambda _request: httpx.Response(code))
    try:
        response = await post_import(auth_client, token="")
    finally:
        await client.aclose()

    assert response.status_code == 422
    assert message in response.text
    assert await count_todos(db_session) == 0


async def test_import_issues_page_and_auth(client):
    page = await client.get("/import_issues")
    anonymous = await client.post(
        "/import_issues",
        data={"url": "https://gitlab.com/group/project", "token": TOKEN},
    )

    assert page.status_code == 200
    # type="url" не даёт браузеру отправить адрес без https://
    assert 'type="url"' not in page.text
    assert 'type="password"' in page.text
    assert 'autocomplete="off"' in page.text
    assert "Открытый проект импортируется без токена" in page.text
    assert 'name="token"' in page.text
    assert "required" not in page.text.split('name="token"', 1)[1].split(">", 1)[0]
    assert "data-confirm=" in page.text
    assert anonymous.status_code == 401


async def test_token_is_not_logged(app, auth_client, caplog):
    """SPEC §9 B4: токена нет ни в loguru, ни в стандартном logging (httpx)."""
    from loguru import logger

    def timeout(request):
        raise httpx.TimeoutException("slow", request=request)

    def crash(request):
        raise RuntimeError("сбой транспорта")

    scenarios = [
        (lambda request: httpx.Response(200, json=[gitlab_issue()]), 200),
        (lambda request: httpx.Response(401, json={"message": "401 Unauthorized"}), 422),
        (timeout, 422),
    ]
    messages: list[str] = []
    sink_id = logger.add(messages.append, level="DEBUG", format="{message}\n{exception}")
    caplog.set_level("DEBUG")
    try:
        for handler, status in scenarios:
            client = mock_client(app, handler)
            try:
                assert (await post_import(auth_client)).status_code == status
            finally:
                await client.aclose()
        # Непредвиденная ошибка уходит в обработчик 500, он пишет traceback в лог.
        client = mock_client(app, crash)
        try:
            with pytest.raises(RuntimeError):
                await post_import(auth_client)
        finally:
            await client.aclose()
    finally:
        logger.remove(sink_id)

    logged = "\n".join(messages) + caplog.text
    assert "Необработанная ошибка POST /import_issues" in logged
    assert TOKEN not in logged
