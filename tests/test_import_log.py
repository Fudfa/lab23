from datetime import UTC, datetime

import pytest

from app.config import settings
from app.models import ImportLog

pytestmark = pytest.mark.anyio


async def test_import_log_lists_and_downloads_original_file(
    client, db_session, user, tmp_path, monkeypatch
):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    imports = tmp_path / "imports"
    imports.mkdir()
    content = b"xlsx bytes"
    (imports / "stored.xlsx").write_bytes(content)
    log = ImportLog(
        filename="исходный.xlsx",
        stored_name="stored.xlsx",
        rows=3,
        imported_at=datetime(2026, 11, 26, 10, tzinfo=UTC),
        user_id=user.id,
    )
    db_session.add(log)
    await db_session.commit()

    page = await client.get("/import_log")
    download = await client.get(f"/import_log/{log.id}/file")

    assert page.status_code == 200
    assert "исходный.xlsx" in page.text
    assert "tester" in page.text
    assert f"/import_log/{log.id}/file" in page.text
    assert '<time datetime="2026-11-26T10:00:00Z">' in page.text
    assert download.status_code == 200
    assert download.content == content
    assert "attachment" in download.headers["content-disposition"]


async def test_import_log_handles_deleted_user(client, db_session):
    log = ImportLog(filename="old.xlsx", stored_name="old.xlsx", rows=1)
    db_session.add(log)
    await db_session.commit()

    response = await client.get("/import_log")

    assert response.status_code == 200
    assert "old.xlsx" in response.text
    assert "—" in response.text


@pytest.mark.parametrize("stored_name", ["missing.xlsx", "../outside.xlsx"])
async def test_import_log_file_not_found_or_unsafe(
    client, db_session, tmp_path, monkeypatch, stored_name
):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    (tmp_path / "imports").mkdir()
    log = ImportLog(filename="file.xlsx", stored_name=stored_name, rows=1)
    db_session.add(log)
    await db_session.commit()

    response = await client.get(f"/import_log/{log.id}/file")

    assert response.status_code == 404


async def test_import_log_missing_record(client):
    response = await client.get("/import_log/999999/file")

    assert response.status_code == 404


async def test_import_log_file_rejects_out_of_range_id(client):
    response = await client.get("/import_log/99999999999/file")

    assert response.status_code == 422


async def test_import_log_missing_record_json(client):
    response = await client.get("/import_log/999999/file", headers={"Accept": "application/json"})

    assert response.status_code == 404
    assert response.json() == {"detail": "Файл импорта не найден"}


async def test_import_log_missing_record_html_page(client):
    response = await client.get("/import_log/999999/file", headers={"Accept": "text/html"})

    assert response.status_code == 404
    assert "text/html" in response.headers["content-type"]
    assert "Файл импорта не найден" in response.text
    assert 'class="site-footer"' in response.text
