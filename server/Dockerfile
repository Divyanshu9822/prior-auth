FROM ghcr.io/astral-sh/uv:0.14-python3.15-trixie-slim AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY alembic.ini ./
COPY migrations migrations
COPY src src
RUN uv sync --frozen --no-dev

FROM python:3.15-slim-trixie
RUN useradd --uid 10001 --no-create-home app \
  && install -d -o app -g app /data/files /run/parser
COPY --from=build /app /app
ENV PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
USER app
CMD ["uvicorn", "prior_auth.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--limit-concurrency", "200", "--proxy-headers", "--forwarded-allow-ips", "*"]
