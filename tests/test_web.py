from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from starlette.requests import Request

from app.web import safe_next, url_with


def make_request(path, params=()):
    query = urlencode(params).encode()
    return Request(
        {"type": "http", "method": "GET", "path": path, "query_string": query, "headers": []}
    )


def query(url):
    return parse_qs(urlsplit(url).query)


def test_url_with_replaces_and_keeps_others():
    url = url_with(make_request("/list", [("page", "2"), ("limit", "5")]), page=3)
    assert urlsplit(url).path == "/list"
    assert query(url) == {"page": ["3"], "limit": ["5"]}


def test_url_with_none_removes_param():
    assert (
        url_with(make_request("/list", [("page", "2"), ("limit", "5")]), page=None)
        == "/list?limit=5"
    )
    assert url_with(make_request("/list", [("page", "2")]), page=None) == "/list"


def test_url_with_keeps_repeated_tag():
    request = make_request("/list", [("tag", "учёба"), ("tag", "планы"), ("page", "3")])
    assert query(url_with(request, page=1)) == {"tag": ["учёба", "планы"], "page": ["1"]}


def test_url_with_list_replaces_repeated_tag():
    request = make_request("/list", [("tag", "учёба"), ("limit", "5")])
    assert query(url_with(request, tag=["личное", "планы"])) == {
        "limit": ["5"],
        "tag": ["личное", "планы"],
    }


def test_safe_next_keeps_relative_path():
    assert safe_next("/list?page=2") == "/list?page=2"
    # Кнопка бота «Новая задача» (спека 039): якорь переживает вход.
    assert safe_next("/list#title") == "/list#title"


@pytest.mark.parametrize(
    "value", ["https://evil.com", "//evil.com", "/\\evil", "/\t/evil.com", "evil", "", None]
)
def test_safe_next_rejects_everything_else(value):
    assert safe_next(value) == "/list"
    assert safe_next(value, default="/") == "/"
