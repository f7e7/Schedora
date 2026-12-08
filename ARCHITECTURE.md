# Schedora architecture

## Greenfield rebuild

The Phase 02 application lives in [rebuild](rebuild/README.md), with independent backend and frontend packages, its own migration chain, and a distinct Compose project and PostgreSQL volume. FastAPI hosts the versioned API. Its application factory wires Pydantic settings, one SQLAlchemy pool per process, structured logs and the health router. React and Vite serve a Persian RTL shell and proxy development API requests from the same origin. Persistence stays behind the database boundary. Add domain and application modules as use cases enter scope.

The stack starts PostgreSQL, runs the Alembic migration service, starts the API, then starts the frontend after API readiness. Readiness verifies the database's declared migration revision. The initial revision establishes Alembic history for the rebuild schema. Scheduling workers, Redis and Celery are deferred until an actual workload exists. The [technical design](docs/rebuild/technical-design.md) describes the planned modular boundaries.

Phase 03 adds the [academic domain](DOMAIN_MODEL.md#greenfield-phase-03), [PostgreSQL schema](DATABASE_SCHEMA.md#greenfield-phase-03), and internal transactional application commands under the same backend package.

## Legacy architecture reference

Schedora is a modular monolith with one PostgreSQL database and one backend codebase. FastAPI serves the versioned API. Celery workers run the same application code in separate processes, with Redis for transport. React and Vite serve the development frontend. Docker Compose manages the service topology.

## Dependencies and runtime

```mermaid
flowchart LR
  Browser --> Frontend["React / Vite"]
  Frontend --> API["FastAPI /api/v1"]
  API --> App["Application services and ports"]
  App --> Domains["Typed academic and scheduling domains"]
  API --> DB[(PostgreSQL)]
  Worker["Celery worker"] --> App
  Worker --> DB
  Beat["Celery beat"] --> Broker[(Redis)]
  Broker --> Worker
  App -. "object storage port" .-> Store["Local or S3-compatible"]
  API --> Metrics["Prometheus and Grafana"]
  API -. "optional OTLP" .-> Collector["OpenTelemetry Collector"]
```

- **Domain** · `backend/schedora/domains` owns rules, academic types, model input and output contracts, and the independent validator. Domain code cannot import API, worker, database, or browser code.
- **Application** · `backend/schedora/application` owns use-case boundaries and ports. It resolves scoped commands, starts transactions through dependencies, and coordinates domain results.
- **Persistence** · `backend/schedora/persistence` owns SQLAlchemy mappings, transaction scopes, and PostgreSQL queries. Migrations are in `backend/migrations`.
- **Infrastructure** · `backend/schedora/infrastructure` contains Redis/Celery integration, storage adapters, and application logging. Select adapters at composition boundaries.
- **Interfaces** · `backend/schedora/api` owns FastAPI routes and schemas. `frontend/src` consumes versioned contracts through a same-origin development proxy. No solver decisions run in React.

The backend application factory wires typed settings, the database, and dependency checks. Independent use cases can run in a worker or tests without FastAPI. PostgreSQL owns all authoritative state. Files have tenant-scoped object keys with UUIDs. Authorized file metadata resides in PostgreSQL. Local object storage uses a shared volume for one deployment, or use S3-compatible storage through the port and an approved credential provider.

## Domain ownership

- **Identity and academic administration** · `domains/identity` owns tenant grants. `domains/academic` owns institutions, organizational scope, and teaching data. A university is the tenant boundary. Use trusted identity-derived context for requests and enforce tenant predicates and appropriately scoped relations in persistence. The academic schema enforces tenant and semester scope. The identity application resolves active memberships and grants before university data access. See the [security architecture](SECURITY_ARCHITECTURE.md).
- **Data interchange, calendar, and credits** · `domains/interchange` owns coordinated Excel import and export use cases using shared validation. `domains/calendar` owns dated occurrences and recurrence. `domains/workload` owns teaching requirements, credits, and workload calculations.
- **Inference, compilation, and solving** · `domains/knowledge` owns typed rules, facts, and versioned evidence. `domains/constraints` compiles an immutable semester snapshot into explicit mathematical inputs. `domains/scheduling` solves with CP-SAT and records objective bounds and termination separately. Its public contracts use application-owned IDs and values.
- **Validation and diagnostics** · `domains/validation` independently checks assignments against the pinned source snapshot, including completeness and contact time. It must own its evaluation and be callable without CP-SAT. `domains/diagnosis` derives model-backed conflict evidence.
- **Schedule changes and alternatives** · `domains/recommendations` verifies candidate corrective actions and proves minimality when possible. `domains/partial` owns partial coverage and omissions. `domains/scenarios` isolates hypothetical inputs. `domains/repair` protects locked and elapsed occurrences and computes bounded edits.
- **Delivery and governance** · `domains/reporting` handles integrations and revision-bound reporting. `domains/publication` owns approval and activation of independently validated revisions. `domains/notifications` owns audience selection and delivery state. `domains/audit` owns traceable governance evidence.

Phase 02 establishes these package boundaries. The academic calendar package has explicit local-to-UTC conversion, and the knowledge package has a typed forward inference kernel. Phase 03 adds the [academic domain model](DOMAIN_MODEL.md), [database schema](DATABASE_SCHEMA.md), and scoped academic and schedule repositories and services. A native CP-SAT smoke verifies installation. Later domain behavior is scheduled in the [roadmap](DEVELOPMENT_ROADMAP.md).

## Jobs and data integrity

A caller provides a trusted `TenantContext` and an idempotency key scoped to tenant, actor, and job kind. PostgreSQL persists a unique job and its state. Beat emits a periodic dispatch task. That task leases eligible database rows using `FOR UPDATE SKIP LOCKED` and sends only identifiers to Redis. Unclaimed queued work becomes eligible again. The worker claims a row in one transaction using both tenant and job IDs, reloads the actor and job type from PostgreSQL, and ignores duplicate deliveries after claim. The health probe is the only registered handler.

Cancellation marks a queued or running row as cancelled, fencing completion. Running handlers must check their job context at appropriate boundaries. Any future side effects must be idempotent and fenced within the same database transaction as their state change. Soft and hard execution limits are applied to worker tasks, and expired running rows are marked failed after worker loss or timeout. This foundation recovers queued delivery and records interrupted execution as terminal failure. A new approved attempt after terminal failure needs a new intent key. Celery uses prefork for execution limits. Compose also bounds the worker container with `SCHEDORA_WORKER_CPUS` and `SCHEDORA_WORKER_MEMORY`. Tune these defaults against representative workloads before introducing solver jobs.

Store event timestamps in UTC-aware PostgreSQL columns. Treat local academic dates and wall times as separate business inputs with institution-approved IANA zones. Normalize at occurrence expansion, handling nonexistent and ambiguous times explicitly. Use integer minutes and exact quantities for future contact times.

## Greenfield Phase 08A module and release boundaries

The active design lives in [rebuild technical design](docs/rebuild/technical-design.md). The independently versioned `rebuild/` modular monolith uses PostgreSQL as the authoritative store. Policy resolution freezes inputs upstream of CP-SAT. An independent validator gates every complete revision. Governance consumes validation evidence and report/dashboard read services consume only scope-authorized projections. PostgreSQL job delivery precedes any decision to introduce another runtime dependency. The [coverage audit](docs/rebuild/requirements-traceability.md) separates shipped behavior, missing runtime and policy decisions. Phase 25 dashboard acceptance precedes final security and pilot gates.

## Greenfield Phase 10

The [semester capture service](docs/rebuild/semester-validation.md) freezes PostgreSQL inputs and approved policy selection into a canonical, digest-addressed snapshot. Candidate revisions store the independent validator's result for that exact snapshot. The validator uses frozen UTC windows and explicit placements as inputs. Solver jobs and publication remain separate consumers of this evidence.

## Greenfield Phase 11

The [CP-SAT service and PostgreSQL worker](docs/rebuild/cp-sat-jobs.md) consume frozen snapshots. Database leases, unique attempt tokens and terminal evidence separate transport failure from mathematical result. Approved hard rules constrain the solver domain. The independent validator gates saved incumbents.
