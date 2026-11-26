---
name: todo-compose
description: Docker, compose, PostgreSQL и миграции проекта — Dockerfile, compose.yaml и override, профили e2e и tg, переменные окружения, Alembic. Используй, когда меняешь эти файлы, добавляешь сервис или переменную, правишь схему БД или чинишь запуск.
---

# Docker, БД и миграции

## Устройство (SPEC §13.1)

- `compose.yaml` — режим пользователя:
  - `db`: `postgres:17-alpine`, том `pgdata`, healthcheck;
  - `app`: target `prod`, миграции при старте, том `appdata:/data`, порт 8000.
- `compose.override.yaml` подхватывается автоматически — это режим разработчика: target `dev`, код смонтирован, `--reload`.
- Профили: `e2e` (сервис `e2e`, запускается в проекте `-p todo-e2e`) и `tg` (`bot`, `ngrok`).
- Сервисы обращаются друг к другу по имени: `db:5432`, `app:8000`. Порт БД наружу не публикуется.

## Правила

- Теги образов закреплены, приложение работает не от root, данные лежат в именованных томах.
- Секреты хранятся только в `.env`, который не попадает в git. В `.env.example` — имя каждой переменной и безопасный пример.
- Зависимости между сервисами — `depends_on: condition: service_healthy`. У сервиса, от которого зависят, есть healthcheck.
- Новая Python-зависимость: `docker compose run --rm app uv add <пакет>`, затем `docker compose build`. При конфликте в `uv.lock` берётся версия из `main`, потом `uv lock`.

## Миграции

1. Поменяй `app/models.py` — только по согласованию с руководителем: схема уже полная.
2. `docker compose run --rm app alembic revision --autogenerate -m "<что меняет>"`. Прочитай файл и поправь типы, имена ограничений и перенос данных.
3. Проверки:
   - `alembic upgrade head` на пустой БД и `alembic downgrade -1` проходят без ошибок;
   - `alembic check` не находит расхождений;
   - `alembic heads` показывает одну head.
4. Миграции из `main` не редактируются. Если после rebase появилась новая head, перенеси на неё `down_revision` своей миграции.

## Проверка перед PR

1. `docker compose config -q`.
2. `docker compose up --build -d` и `docker compose ps`: все сервисы в состоянии healthy.
3. `/healthz` и `/list` открываются, чтение и запись в БД работают.
4. После `docker compose restart` данные и файлы на месте.
5. Режим пользователя `docker compose -f compose.yaml up --build` тоже поднимается.

## Данные

- `docker compose down` тома сохраняет. `down -v` удаляет данные, поэтому он применяется к одноразовому стенду `todo-e2e`, а к основному проекту — только по явной просьбе человека.
- Telegram-стек проверяется по HTTPS (ngrok) с тестовым ботом.
