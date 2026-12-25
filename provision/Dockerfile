FROM python:3.13.18-alpine3.25

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    NAH_DESIRED_TOML=/app/desired.toml \
    PATH=/app/.venv/bin:$PATH \
    PYTHONPATH=/app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY __init__.py __main__.py apply.py config.py verify.py /app/provision/
COPY seed /app/provision/seed/
COPY services /app/provision/services/

ENTRYPOINT ["python", "-m", "provision"]
