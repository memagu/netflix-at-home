FROM python:3.13.18-alpine3.25

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    NAH_STACK_TOML=/app/stack.toml \
    PATH=/app/.venv/bin:$PATH \
    PYTHONPATH=/app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY __init__.py __main__.py apply.py config.py verify.py /app/provisioner/
COPY seed /app/provisioner/seed/
COPY services /app/provisioner/services/

ENTRYPOINT ["python", "-m", "provisioner"]
