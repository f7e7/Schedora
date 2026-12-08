FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
COPY . .
RUN --mount=type=cache,target=/root/.cache/pip pip install --timeout 120 '.[dev]'
CMD ["uvicorn", "schedora.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
