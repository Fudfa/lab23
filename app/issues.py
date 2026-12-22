"""Импорт issues проекта GitLab в задачи (SPEC §9 B4)."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import quote, urlsplit

import httpx
from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse

from app.auth import CurrentUser
from app.db import SessionDep
from app.models import DETAILS_MAX, TITLE_MAX, Source, Tag, Todo
from app.web import templates

MAX_PAGES = 50
PER_PAGE = 100
GITLAB_TIMEOUT = 10.0

router = APIRouter()


@dataclass(frozen=True)
class GitLabProject:
    base: str
    path: str


class GitLabImportError(Exception):
    pass


async def get_gitlab_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(timeout=GITLAB_TIMEOUT) as client:
        yield client


GitLabClient = Annotated[httpx.AsyncClient, Depends(get_gitlab_client)]


def parse_project_url(value: str) -> GitLabProject:
    value = value.strip()
    parsed = urlsplit(value if "://" in value else f"https://{value}")
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError("Укажите URL проекта с http:// или https://")
    path = parsed.path.strip("/")
    if not path:
        raise ValueError("В URL нет пути проекта")
    return GitLabProject(f"{parsed.scheme}://{parsed.netloc}", path)


def _parse_gitlab_datetime(value: object, field: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise GitLabImportError(f"{field}: нужна дата")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise GitLabImportError(f"{field}: неверная дата") from error
    if parsed.tzinfo is None:
        raise GitLabImportError(f"{field}: дата должна содержать часовой пояс")
    return parsed.astimezone(UTC)


def issue_to_todo(issue: object, author_id: int) -> Todo:
    if not isinstance(issue, dict):
        raise GitLabImportError("GitLab вернул issue неверного формата")
    identity = issue.get("iid", "?")
    title = issue.get("title")
    if not isinstance(title, str) or not title.strip():
        raise GitLabImportError(f"Issue {identity}: пустой title")
    title = title.strip()
    if len(title) > TITLE_MAX:
        raise GitLabImportError(f"Issue {identity}: title длиннее {TITLE_MAX} символов")
    description = issue.get("description")
    if description is None:
        details = ""
    elif isinstance(description, str):
        details = description
    else:
        raise GitLabImportError(f"Issue {identity}: description должна быть строкой")
    if len(details) > DETAILS_MAX:
        details = f"{details[: DETAILS_MAX - 1]}…"

    created_at = _parse_gitlab_datetime(issue.get("created_at"), f"Issue {identity} created_at")
    completed = issue.get("state") == "closed"
    closed_at = None
    if completed:
        closed_at = _parse_gitlab_datetime(
            issue.get("closed_at") or issue.get("updated_at"),
            f"Issue {identity} closed_at",
        )
        if closed_at < created_at:
            raise GitLabImportError(f"Issue {identity}: closed_at раньше created_at")
    return Todo(
        title=title,
        details=details,
        completed=completed,
        tag=Tag.PLANS,
        source=Source.ISSUES,
        created_at=created_at,
        closed_at=closed_at,
        author_id=author_id,
    )


def _project_endpoint(project: GitLabProject) -> str:
    return f"{project.base}/api/v4/projects/{quote(project.path, safe='')}"


async def project_is_public(client: httpx.AsyncClient, project: GitLabProject) -> bool:
    """Открытый проект виден без токена. Неверный токен сюда не отправляется."""
    try:
        response = await client.get(_project_endpoint(project), timeout=GITLAB_TIMEOUT)
    except httpx.InvalidURL as error:
        raise GitLabImportError("Неверный URL проекта") from error
    except (httpx.TimeoutException, httpx.NetworkError) as error:
        raise GitLabImportError("GitLab недоступен") from error
    if response.status_code != status.HTTP_200_OK:
        return False
    try:
        payload = response.json()
    except ValueError:
        return False
    return isinstance(payload, dict) and payload.get("visibility") == "public"


def _response_error(response: httpx.Response, *, has_token: bool) -> str | None:
    if response.status_code in {status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN}:
        if has_token:
            return "Нет доступа: проверьте токен"
        return "Проект закрыт: укажите токен"
    if response.status_code == status.HTTP_404_NOT_FOUND:
        return "Проект не найден"
    if response.is_error:
        return f"GitLab ответил {response.status_code}"
    return None


async def load_issues(
    client: httpx.AsyncClient, project: GitLabProject, token: str
) -> list[object]:
    endpoint = f"{project.base}/api/v4/projects/{quote(project.path, safe='')}/issues"
    headers = {"PRIVATE-TOKEN": token} if token else {}
    result: list[object] = []
    page = 1
    visited: set[int] = set()
    for _ in range(MAX_PAGES):
        if page in visited:
            raise GitLabImportError("Неожиданный ответ GitLab")
        visited.add(page)
        try:
            response = await client.get(
                endpoint,
                params={
                    "per_page": PER_PAGE,
                    "page": page,
                    "order_by": "created_at",
                    "sort": "asc",
                },
                headers=headers,
                timeout=GITLAB_TIMEOUT,
            )
        except (httpx.TimeoutException, httpx.NetworkError) as error:
            raise GitLabImportError("GitLab недоступен") from error
        if message := _response_error(response, has_token=bool(token)):
            raise GitLabImportError(message)
        try:
            payload = response.json()
        except ValueError as error:
            raise GitLabImportError("Неожиданный ответ GitLab") from error
        if not isinstance(payload, list):
            raise GitLabImportError("Неожиданный ответ GitLab")
        result.extend(payload)
        next_page = response.headers.get("X-Next-Page", "").strip()
        if not next_page:
            return result
        if not next_page.isdecimal() or int(next_page) < 1:
            raise GitLabImportError("Неожиданный ответ GitLab")
        page = int(next_page)
    raise GitLabImportError("GitLab вернул больше 50 страниц")


@router.get("/import_issues", response_class=HTMLResponse)
async def import_issues_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "issues/index.html")


@router.post("/import_issues", response_class=HTMLResponse)
async def import_issues(
    request: Request,
    session: SessionDep,
    user: CurrentUser,
    client: GitLabClient,
    url: Annotated[str, Form()] = "",
    token: Annotated[str, Form()] = "",
) -> HTMLResponse:
    try:
        try:
            project = parse_project_url(url)
        except ValueError as error:
            raise GitLabImportError(str(error)) from error
        # Открытый проект импортируется без токена: чужой или пустой токен не мешает.
        if await project_is_public(client, project):
            token = ""
        raw_issues = await load_issues(client, project, token)
        todos = [issue_to_todo(issue, user.id) for issue in raw_issues]
    except GitLabImportError as error:
        return templates.TemplateResponse(
            request,
            "issues/index.html",
            {"error": str(error), "url": url},
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    session.add_all(todos)
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    return templates.TemplateResponse(
        request,
        "issues/index.html",
        {"imported": len(todos), "url": url},
    )
