ARG PYTHON_IMAGE=python:3.12-slim@sha256:57cd7c3a7a273101a6485ba99423ee568157882804b1124b4dd04266317710de
FROM ${PYTHON_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv==0.13.12 && uv sync --locked --no-install-project --no-cache
ENV PATH="/app/.venv/bin:${PATH}"

RUN groupadd --system --gid 10001 schedora && \
    useradd --uid 10001 --gid 10001 --home-dir /home/schedora --no-create-home --shell /usr/sbin/nologin schedora && \
    mkdir -p /var/lib/schedora/objects /var/lib/schedora/mail /home/schedora && \
    chown schedora:schedora /app /var/lib/schedora/objects /var/lib/schedora/mail /home/schedora
COPY --chown=10001:10001 . .
USER 10001:10001
CMD ["uvicorn", "schedora.api.app:app_from_environment", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
