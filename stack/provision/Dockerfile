FROM python:3.13.18-alpine3.25

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    NAH_DESIRED_TOML=/app/desired.toml \
    PATH=/app/.venv/bin:$PATH \
    PYTHONPATH=/app/src

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY src /app/src

ENTRYPOINT ["python", "-m", "provision"]
