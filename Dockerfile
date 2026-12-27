FROM python:3.12-slim AS dependencies
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.12-slim
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1
COPY --from=dependencies /app/.venv .venv
COPY woertle/ woertle/
RUN install -d -o 10001 -g 10001 /app/data
USER 10001:10001
VOLUME ["/app/data"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8080/health', timeout=3).close()"]
# Initialize SQLite and enable WAL once, before the workers start.
CMD ["gunicorn", "--preload", "--no-control-socket", "--forwarded-allow-ips", "", "--workers", "2", "--bind", "0.0.0.0:8080", "woertle.app:create_app()"]
