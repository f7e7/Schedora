# ADR 0002 · Durable jobs in PostgreSQL

Status · Accepted for Phase 02.

Persist background job intent, tenant scope, and outcomes in PostgreSQL. Use Redis and Celery for bounded delivery, a periodic dispatcher for queued work, and database claim fencing to handle duplicates. Treat cancellation and expiration as terminal state transitions. Use polling checkpoints and bounded worker execution.

PostgreSQL and Redis cannot share one write transaction. The database dispatch lease allows recovery if a process stops after the database commit and before broker publication. A worker that dies after claim leaves an expiring running row and produces terminal failure evidence. Automatic resumption of partially applied business operations requires purpose-specific idempotency and is deferred until such handlers exist.
