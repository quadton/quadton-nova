FROM mcr.microsoft.com/devcontainers/python:1-3.12-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    git curl ca-certificates build-essential sqlite3 \
    wmctrl xdotool scrot imagemagick \
    && rm -rf /var/lib/apt/lists/*

# Playwright browsers are optional and large; install on demand:
#   pip install playwright && playwright install chromium
ENV NOVA_ENV=development
