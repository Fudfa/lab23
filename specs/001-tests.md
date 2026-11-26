# 001. Тестовый стенд и e2e (задача D1)

Общий стенд для всех тестов: фикстуры по контракту SPEC §12.3, отдельная БД `todo_test`, хелперы для xlsx и png, сервис `e2e` с Playwright и smoke-сценарий E1. Ссылка: SPEC §9 D1, §12.

**Зависимость:** A1 должен быть в `origin/main`. Сейчас A1 лежит только в `origin/branch-A` (коммит `4aee5a7`). Ветка `1-tests` создана от `origin/main` и будет перебазирована после merge A1.

## Данные

Схема не меняется. Тестовая БД — `TEST_DATABASE_URL` (уже объявлена в `.env.example` задачей A1), имя `todo_test`.

## Правила

1. `tests/conftest.py` — единственный источник фикстур §12.3: `anyio_backend`, `database_url`, `db_session`, `app`, `client`, `user`, `auth_client`, `todo_factory`, `data_dir`. Имена и поведение совпадают с §12.3.
2. `database_url` создаёт БД `todo_test`, если её нет, и один раз за прогон делает `alembic upgrade head` (как во временном `tests/stand_a.py` потока A).
3. `db_session`: одна транзакция на тест, `join_transaction_mode="create_savepoint"`, после теста откат. Commit приложения наружу не выходит.
4. `app`: `create_app()` с подменой `get_session` на `db_session`. `client`: анонимный, `auth_client`: с cookie входа пользователя `user`.
5. `user` — `tester` с паролем `tester-pass`. Пароль хешируется `password_hash` из `app/auth.py`.
6. `todo_factory(title=…, tag=…, completed=False, created_at=…)` создаёт и возвращает `Todo`, сохраняя в `db_session`.
7. `data_dir` — `tmp_path`, внутри создаются `uploads/` и `imports/`. `settings.data_dir` на время теста подменяется через `monkeypatch`.
8. `tests/helpers.py`:
   - `make_xlsx(rows, columns=EXCEL_COLUMNS) -> bytes`;
   - `make_png(size=(8, 8), color=(255, 0, 0)) -> bytes`.
   Библиотеки openpyxl и Pillow импортируются внутри функций. Эти зависимости приходят с задачами B2 и D3.
9. Pytest настраивается в `[tool.pytest.ini_options]` файла `pyproject.toml`:
   - `anyio_backend = "asyncio"`;
   - `addopts = "-m 'not e2e' --strict-markers"`;
   - маркер `e2e` объявлен.
10. Dev-зависимость `pytest-randomly` ставится через `uv add --dev pytest-randomly` (уточнение: порядок тестов перемешивается, поэтому прогон на одном и том же коде может отличаться по порядку, но не по результату).
11. Тест не зависит от порядка: данные одного теста не видны в следующем (проверяется в `tests/test_isolation.py`).
12. e2e:
    - образ `docker/e2e/Dockerfile` собирается из `mcr.microsoft.com/playwright/python:<тег>` с закреплённым тегом, плюс `pytest-playwright` той же версии (уточнение: точный тег подбираю при сборке и пишу в Dockerfile);
    - сервис `e2e` в `compose.yaml` в профиле `e2e`, переменная `BASE_URL=http://app:8000` (уже в `.env.example`);
    - запуск отдельным compose-проектом: `docker compose -p todo-e2e --profile e2e run --rm e2e`, чтобы не трогать данные разработки;
    - при падении скриншот и трейс сохраняются в `tests/e2e/artifacts/`, папка в `.gitignore`.
13. Сценарий E1 (smoke): открыть `/` и `/list`, войти под `user`/`user`, создать задачу, увидеть её, удалить.
14. Локаторы — по роли и подписи (`get_by_role`, `get_by_label`).

## Интерфейс

- Файлы фундамента: `tests/conftest.py`, `tests/helpers.py`, `tests/e2e/conftest.py`, `tests/e2e/test_smoke.py`, `tests/test_isolation.py`, `docker/e2e/Dockerfile`, `pyproject.toml` (секция pytest и dev-зависимость), `compose.yaml` (сервис `e2e`), `.gitignore` (артефакты e2e), README (короткий раздел про тесты и e2e).
- Команды:
  - `docker compose run --rm app pytest` — все тесты кроме e2e;
  - `docker compose -p todo-e2e --profile e2e run --rm e2e` — e2e.

## Ошибки

| Ситуация | Поведение |
|---|---|
| `TEST_DATABASE_URL` не задана | фикстура `database_url` падает с понятным сообщением, тесты не идут на рабочую БД `todo` |
| `todo_test` не существует | создаётся один раз за прогон |
| Миграции не применяются | прогон останавливается на первой ошибке, вывод alembic виден |
| e2e упал | скриншот и трейс в `tests/e2e/artifacts/` |

## Проверка

- `tests/test_isolation.py`: первый тест создаёт пользователя и задачу через `db_session`, второй проверяет, что таблицы пусты. Два теста подряд запускаются в случайном порядке.
- `tests/test_isolation.py` (второй блок): `data_dir` изолирован, файлы первого теста не видны во втором.
- Критерии приёмки из SPEC §9 D1:
  - `docker compose run --rm app pytest` зелёный два раза подряд, в случайном порядке. Рабочая БД `todo` не тронута (проверка: строки в `todo` до и после не меняются).
  - Задача, созданная в одном тесте, не видна в следующем.
  - e2e smoke проходит локально и в CI.
- e2e: E1 (smoke), см. правило 13. Уточнение: E1 полностью работает только после C1 (создание и удаление задач) и A2 (вход). До этого в D1 smoke проверяет открытие `/`, `/list` и вход; полный сценарий включается после merge C1.

## Не входит

- `tests/stand_a.py` и строки `pytest_plugins` в файлах потока A. Удаляются отдельным шагом после merge D1: это правка чужих файлов, её делает владелец A с согласия (SPEC §5.4).
- Линтеры, pre-commit, CI — B1.
- Сами тесты ручек — владельцы своих областей (`tests/test_<область>.py`).
- Обработчики ошибок, стили, `app.js` — D2.
- Пакет openpyxl и Pillow — B2 и D3.
- Фикстуры GitLab, Telegram, ngrok: не нужны в D1 (SPEC §12.5).

## Открытые вопросы к руководителю и участнику 1

1. Тег образа Playwright: можно ли взять версию, которая есть в lock-файле (`pytest-playwright` и Playwright сейчас не в зависимостях)?
2. E1 до C1: допустимо ли, что в D1 smoke проверяет только вход и открытие страниц, а создание и удаление включаются после C1?
3. Удаление `tests/stand_a.py`: делает участник 1 в своём PR после merge D1, или я в D1 меняю `pytest_plugins` в файлах A с его согласия?
