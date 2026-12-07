"""e2e-стенд: адрес приложения из BASE_URL (сервис app в compose-сети)."""

import os
import socket
from urllib.parse import urlsplit, urlunsplit

import pytest


@pytest.fixture(scope="session")
def base_url() -> str:
    url = os.environ.get("BASE_URL")
    if not url:
        pytest.fail("BASE_URL не задана: e2e запускается через compose-профиль e2e")
    # Chromium не открывает однословное имя сервиса по http (ERR_SSL_PROTOCOL_ERROR),
    # поэтому имя заменяется адресом, который compose-сеть отдаёт тем же резолвером.
    parts = urlsplit(url)
    if parts.hostname and "." not in parts.hostname:
        ip = socket.gethostbyname(parts.hostname)
        netloc = f"{ip}:{parts.port}" if parts.port else ip
        url = urlunsplit(parts._replace(netloc=netloc))
    return url
