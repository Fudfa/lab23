"""Сценарий E1 (smoke). Часть D1: стенд отвечает в браузере. Полный сценарий (вход, создание, удаление) — после C1 и A2."""

import json

import pytest

pytestmark = pytest.mark.e2e


def test_smoke_stand_answers_in_browser(page, base_url):
    response = page.goto(f"{base_url}/healthz")
    assert response is not None
    assert response.status == 200
    assert json.loads(response.text()) == {"status": "ok"}
