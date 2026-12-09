FROM python:3.12-slim AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
COPY . .

FROM base AS production
RUN --mount=type=cache,target=/root/.cache/pip pip install --timeout 120 . \
    && groupadd --gid 10001 schedora \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin schedora
USER 10001:10001
CMD ["uvicorn", "schedora.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

FROM base AS development
RUN --mount=type=cache,target=/root/.cache/pip pip install --timeout 120 '.[dev]'
CMD ["uvicorn", "schedora.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
