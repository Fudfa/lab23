# D4. Telegram: бот, HTTPS, mini app, данные пользователя (задача D4)

Бот на aiogram, кнопка WebApp, HTTPS через ngrok, текущий фронт как mini app, страница `/tg` с данными пользователя Telegram. Ссылка: SPEC §9 D4, §13. Пункты ТЗ: 3.1.8, 3.3.8, 3.2.8, 3.4.8.

**Зависимости:** A1 и D2 (адаптивность и `app.js`, `telegram-web-app.js` в `base.html`). Ветка `D4-telegram` от `D2-design`, после слияния D2 в `main` — rebase на `main`. Вместо номера issue в имени спеки используется ID задачи `d4`, как у остальных спек.

**Вручную, до начала кода (это делает владелец, в репозиторий не попадает):**
- бот создан у @BotFather, токен `BOT_TOKEN` в `.env`;
- аккаунт ngrok, статический домен `NGROK_DOMAIN`, токен `NGROK_AUTHTOKEN` в `.env`.

## Данные

Схема не меняется. Бот и страница `/tg` с БД не работают.

## Правила

1. `app/bot.py` на aiogram 3, long polling. При старте ставит кнопку меню типа WebApp на `WEBAPP_URL`.
2. На `/start` бот отвечает сообщением «Откройте ToDo» с кнопкой `WebAppInfo(url=WEBAPP_URL)`.
3. Сервис `bot` в `compose.yaml` в профиле `tg`: тот же образ, `command: python -m app.bot`, `depends_on: app healthy`.
4. Сервис `ngrok` в профиле `tg`: образ `ngrok/ngrok` с закреплённой версией, команда `http app:8000 --url=$NGROK_DOMAIN`, переменная `NGROK_AUTHTOKEN` из `.env`.
5. Без профиля `tg` основной стек поднимается без токенов: переменные `BOT_TOKEN`, `NGROK_*` пустые по умолчанию в `.env.example`, и приложение не читает их при старте.
6. `WEBAPP_URL=https://<домен>/list`. Через ngrok `COOKIE_SECURE=true` (переменная в `.env.example` с пояснением).
7. `app/tg.py` и `templates/tg/index.html`:
   - `GET /tg` отвечает 200 HTML;
   - страница читает `Telegram.WebApp.initDataUnsafe.user` (`id`, `first_name`, `last_name`, `username`, `language_code`, `photo_url`) и выводит их;
   - вне Telegram: «Откройте эту страницу из бота».
8. Сервер данные Telegram не использует, поэтому подпись `initData` не проверяется. Обязательный комментарий `# shortcut: initData не проверяется, если сервер начнёт использовать данные пользователя, нужна проверка HMAC-SHA256 с ключом из BOT_TOKEN`.
9. Mini app: текущий фронт открывается в Telegram без отдельной вёрстки. Внутри Telegram вызываются `Telegram.WebApp.ready()` и `expand()` (§8.5, `app.js`).
10. Строка «Telegram» в `NAV` (`app/web.py`): путь `/tg`, подпись «Telegram».
11. README: раздел «Telegram» — аккаунт ngrok, домен, токен бота, команда `docker compose --profile tg up --build`.
12. `bot.py` исключён из покрытия (`omit` в `pyproject.toml`, задача B1), но чистые функции (клавиатура с `WEBAPP_URL`, сборка текста ответа) покрыты в `tests/test_tg.py`.

## Интерфейс

- `GET /tg` — HTML.
- Команда бота `/start` — сообщение с кнопкой WebApp.
- Меню бота — кнопка WebApp с `WEBAPP_URL`.
- Файлы: `app/bot.py`, `app/tg.py`, `app/templates/tg/index.html`, `tests/test_tg.py`, сервисы `bot` и `ngrok` в `compose.yaml` (отдельным блоком, профиль `tg`), переменные в `.env.example`, раздел README, строка в `NAV`.

## Ошибки

| Ситуация | Ответ |
|---|---|
| `BOT_TOKEN` пуст при запуске `bot` | сервис завершается с понятным сообщением, остальной стек не падает |
| `/tg` вне Telegram | 200, страница «Откройте эту страницу из бота» |
| Нет `initDataUnsafe.user` | та же страница, пустой блок данных |
| ngrok без домена | сервис завершается, в логе — имя переменной |

## Проверка

- `tests/test_tg.py`:
  - `GET /tg` отвечает 200 и содержит блок данных пользователя;
  - функция, которая строит клавиатуру, возвращает кнопку `WebAppInfo` с `WEBAPP_URL`;
  - функция текста ответа на `/start` возвращает строку с подписью кнопки.
- Ручная проверка (не CI, нужны токены): `/start` в боте → кнопка → HTTPS-страница `/list` открывается; `/tg` внутри Telegram показывает имя пользователя.
- Проверка стека без токенов: `docker compose up --build` поднимается, `/healthz` 200.
- Проверка `docker compose config -q` для профиля `tg` и без него.

## Не входит

- Проверка подписи `initData` (см. правило 8, это отдельная задача при необходимости).
- Оплата, уведомления, push-сообщения от бота.
- Отдельная вёрстка для Telegram: адаптивность даёт D2.
