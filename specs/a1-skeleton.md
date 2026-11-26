# A1. Каркас, PostgreSQL, миграции, Docker (задача A1)

Фундамент для всех потоков: приложение FastAPI, конфигурация, вся схема БД, Alembic и Docker в режимах пользователя и разработчика. Ссылка: SPEC §9 A1. Issue пока нет: когда появится, файл переименовывается в `<NNN>-skeleton.md`.

## Данные

Вся схема §6: `todos`, `users`, `import_log`, перечисления `Tag` и `Source` хранятся как VARCHAR с CHECK. Миграция `0001` создаёт всё сразу.

## Правила

1. `GET /healthz` отвечает 200 `{"status": "ok"}`.
2. При старте создаются `data_dir/uploads` и `data_dir/imports`.
3. `alembic upgrade head` на пустой БД создаёт все таблицы и ограничения §6. `alembic check` не находит расхождений, head одна, `alembic downgrade base` проходит без ошибок.
4. `docker compose up --build` (разработчик, `--reload`) и `docker compose -f compose.yaml up --build` (пользователь) поднимают приложение. Уточнение: оба режима применяют миграции при старте, иначе режим разработчика на чистой машине стартует без таблиц.
5. Процесс в `app` работает от `app` (uid 1000), порт БД наружу не открыт, данные лежат в томах `pgdata` и `appdata`.
6. Каждая переменная, которую читает код, есть в `.env.example`; `.env` в `.gitignore`. Уточнение: `DATABASE_URL` тоже обязательна, значения по умолчанию у неё нет.
7. `url_with(request, **changes)` сохраняет текущие параметры, заменяет переданные, `None` убирает параметр, список даёт повторяемый параметр.
8. `safe_next(value, default="/list")` пропускает только путь, который начинается с `/`, но не с `//`, и не содержит `\`. Уточнение: управляющие символы тоже не пропускаются — браузер выбрасывает `\t` и `\n`, и `/\t/evil.com` становится `//evil.com`.

## Интерфейс

- `GET /healthz`, статика `/static`.
- `base.html` — блоки `title`, `content`, `scripts` и подвал-цикл по `NAV`. Оформление — D2.

## Ошибки

| Ситуация | Ответ |
|---|---|
| Нет `SECRET_KEY` или `DATABASE_URL` | приложение не стартует, pydantic называет переменную |

## Проверка

- `tests/test_health.py`: `/healthz` → 200; lifespan создаёт папки.
- `tests/test_web.py`: `url_with` сохраняет, заменяет и удаляет параметры, повторяемый `tag`; `safe_next` пропускает `/list?page=2`, а `https://evil.com`, `//evil.com`, `/\evil`, `/\t/evil.com` и пустое значение заменяет на `/list`.
- Вручную: оба режима compose, `alembic check`, `heads`, `downgrade base`; после `docker compose restart` данные на месте; `id -u` в контейнере `app` — 1000; `docker compose port db 5432` пуст.

## Не входит

- `[tool.ruff]`, pre-commit, CI — B1. `tests/conftest.py` и `[tool.pytest.ini_options]` — D1. Обработчики ошибок, стили, `app.js`, шапка с навигацией — D2.
