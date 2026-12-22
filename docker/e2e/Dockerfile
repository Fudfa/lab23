# Образ e2e-тестов: браузеры от Playwright, версия совпадает с pip-пакетом playwright.
FROM mcr.microsoft.com/playwright/python:v1.65.2-noble

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN pip install --no-cache-dir \
    "playwright==1.65.2" \
    "pytest==9.2.0" \
    "pytest-playwright==0.10.0" \
    "openpyxl==3.1.5"

WORKDIR /code
COPY pyproject.toml ./
CMD ["pytest", "tests/e2e", "-m", "e2e", "--screenshot", "only-on-failure", "--tracing", "retain-on-failure", "--output", "tests/e2e/artifacts"]
