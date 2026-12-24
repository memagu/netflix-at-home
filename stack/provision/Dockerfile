FROM python:3.13.18-alpine3.25

WORKDIR /app
COPY . /app/provision

ENV PYTHONUNBUFFERED=1 \
    DESIRED_TOML=/app/desired.toml

ENTRYPOINT ["python", "-m", "provision"]
