# ADR 0001 · One modular backend

Status · Accepted for Phase 02.

Use one Python backend codebase and PostgreSQL database with separate API, worker, and dispatcher process roles. Organize business code by capability with application ports and infrastructure adapters. The React frontend consumes the API contract. Keep tenant IDs explicit at transport and persistence boundaries. Revisit database-enforced tenant isolation and role lifecycle at the identity phase.

Academic data, timetable revisions, and approval state need transactional consistency. Process separation lets workers have separate budgets while sessions, schemas, and policies stay under one engineering contract. This choice requires enforcing module ownership in review and providing monitoring for worker backlog and locking.
