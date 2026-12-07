# Schedora
Intelligent Scheduling &amp; Decision Support Platform
Complex Constraints, Simple Schedules.

## Greenfield development

Use the [rebuild setup](rebuild/README.md) for the new application. The [requirements and traceability](docs/rebuild/README.md) describe the rebuild scope.

## Legacy local development

Use Docker with Compose 2.26+ from the repository root.

```bash
cp .env.example .env
docker compose build backend frontend
docker compose up --detach --no-build --wait --wait-timeout 120
```

Open [Schedora](http://127.0.0.1:5173) or [API documentation](http://127.0.0.1:8000/docs). The [readiness endpoint](http://127.0.0.1:8000/api/v1/health/ready) checks PostgreSQL and Redis. The migration service runs before the API and worker. The dispatcher delivers tenant-scoped jobs using Redis.

```bash
docker compose exec -T backend alembic check
docker compose exec -T -e SCHEDORA_RUN_INTEGRATION_TESTS=1 backend pytest
docker compose exec -T frontend npm test
docker compose exec -T frontend npm run build
```

Run browser checks from `frontend` with `npm ci`, `npx --no-install playwright install chromium`, and `npm run test:e2e` while the stack is running. From the repository root, `docker compose down` stops the stack and keeps PostgreSQL and object data.

### Account access

Initialize the first local platform administrator with
`docker compose exec backend python -m schedora.identity_admin bootstrap --email admin@example.com`.
Use the prompted password on the [account screen](http://127.0.0.1:5173/access).
The API uses university-scoped grants to protect academic data, schedules, reports, files, and jobs.
The [security architecture](SECURITY_ARCHITECTURE.md) covers tenant provisioning, local mail, MFA, SSO,
production database roles, and retention. The [permission matrix](PERMISSION_MATRIX.md) lists the available grants.

### Optional observability

Set `SCHEDORA_OTLP_TRACES_ENDPOINT=http://otel:4318/v1/traces` in `.env` and start the `observability` profile with `docker compose --profile observability up --detach` after building the development images. Prometheus runs at [port 9090](http://127.0.0.1:9090), Grafana at [port 3000](http://127.0.0.1:3000), and the collector reports trace reception to its container logs. The Grafana viewer is intended for local development.

### Development references

- [Architecture and domain ownership](ARCHITECTURE.md)
- [Academic domain model](DOMAIN_MODEL.md) and [database schema and synthetic fixture](DATABASE_SCHEMA.md)
- [API standards](API_STANDARDS.md)
- [Coding standards and hooks](CODING_STANDARDS.md)
- [Architecture decisions](docs/adr)
- [Development progress](DEVELOPMENT_PROGRESS.md)
