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

Open `/admin` on the frontend to use the Persian academic forms and XLSX bulk preview. A platform administrator can provision the university and invite its university administrator using the [identity setup](#identity-setup). See [academic data management](../docs/rebuild/academic-data-management.md) for the API, catalog descriptors and worksheet conventions.

The supported versioned workbook catalogs show template downloads and per-row previews. University administrators can export filtered records. [Excel interchange and import policy](../docs/rebuild/excel-interchange.md)

Select a campus academic calendar in `/admin` to preview and record dated sessions. [Calendar setup and recurrence](../docs/rebuild/academic-calendar.md)

The `solver-worker` service runs separately from the API and claims leased scheduling jobs from PostgreSQL. Submit a complete semester snapshot through the scheduling API and inspect the job for its outcome and evidence. [Scheduling operations](../docs/rebuild/cp-sat-jobs.md)

## Academic schema verification

With the isolated stack running, these commands verify migration drift, run integration checks in a disposable PostgreSQL database, and optionally load a synthetic university. Use development credentials with permission to create a test database and temporary role for the integration suite.

```sh
docker compose --env-file .env.example exec -T api alembic check
docker compose --env-file .env.example run --rm --no-deps -e SCHEDORA_RUN_ACADEMIC_INTEGRATION=1 migrate pytest -m integration
docker compose --env-file .env.example run --rm --no-deps migrate python -m schedora.academics.seed --code demo-schedora
```

The seed is opt-in. Repeat runs keep existing edits. The [domain model](../DOMAIN_MODEL.md#greenfield-phase-03) and [database schema](../DATABASE_SCHEMA.md#greenfield-phase-03) describe the application and database invariants.

## Identity setup

The migration container provisions the dedicated runtime database role. Create the first platform account from the migration container using an interactive password prompt.

```sh
docker compose --env-file .env.example run --rm --no-deps migrate python -m schedora.identity.admin create-platform-admin admin@example.test
```

In SaaS mode the platform account can provision universities and invite their university administrators. For an on-premise API, set `SCHEDORA_DEPLOYMENT_MODE=on_premise` and `SCHEDORA_UNIVERSITY_ID` to the fixed UUID. The platform provision route then uses that UUID and cannot provision a second university. Use the same browser origin configured in `SCHEDORA_AUTH_ORIGIN`. The development stack delivers invitations and resets to its private `identity-mail` volume. Retrieve messages only through authorized local container access.

The checked-in Compose profile is for loopback development. Production requires a restricted database login, an HTTPS origin, Secure cookies, and `SCHEDORA_SMTP_HOST` and `SCHEDORA_SMTP_SENDER` with STARTTLS. Set `SCHEDORA_MFA_KEY` to a protected Fernet key to enable TOTP enrollment. [Security design](../SECURITY_ARCHITECTURE.md#greenfield-phase-04)
