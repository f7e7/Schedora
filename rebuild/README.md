# Schedora rebuild

The greenfield foundation uses a dedicated Compose project named `schedora-rebuild`. Its PostgreSQL volume and Alembic chain are separate from the legacy project's. Run commands from this directory. The environment example contains local-only placeholder values. For local overrides, copy it to `.env` and use that file in the commands below.

```sh
docker compose --env-file .env.example up --build --wait
docker compose --env-file .env.example exec -T api alembic check
docker compose --env-file .env.example logs api
docker compose --env-file .env.example down
```

Default loopback ports are 5174 for the Persian browser shell and 8001 for the API. Use `/api/v1/health/live`, `/api/v1/health/ready` and `/docs` on the API. The migration service runs before the API starts. PostgreSQL storage persists when stopping the project. Set a PostgreSQL connection URL directly with `SCHEDORA_DATABASE_URL` when running the API outside Compose. In Compose, use URL-safe database credentials with the example URL template. The Vite proxy target is configurable with `SCHEDORA_API_TARGET`.

## Verification commands

Use Python 3.12 in `backend/` and Node 22 in `frontend/`. Run Playwright while the stack is healthy.

```sh
# backend/
python -m pip install '.[dev]'
ruff check .
ruff format --check .
mypy
pytest

# frontend/
npm ci
npm run format:check
npm run lint
npm run typecheck
npm test
npm run build
npx --no-install playwright install chromium
npm run test:e2e
```

See the [requirements and design](../docs/rebuild/README.md) for phase boundaries.

## Academic schema verification

With the isolated stack running, these commands verify migration drift, run integration checks in a disposable PostgreSQL database, and optionally load a synthetic university. Use development credentials with permission to create a test database and temporary role for the integration suite.

```sh
docker compose --env-file .env.example exec -T api alembic check
docker compose --env-file .env.example exec -T -e SCHEDORA_RUN_ACADEMIC_INTEGRATION=1 api pytest -m integration
docker compose --env-file .env.example exec -T api python -m schedora.academics.seed --code demo-schedora
```

The seed is opt-in. Repeat runs keep existing edits. The [domain model](../DOMAIN_MODEL.md#greenfield-phase-03) and [database schema](../DATABASE_SCHEMA.md#greenfield-phase-03) describe the application and database invariants.
