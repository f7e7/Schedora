# Production operations and recovery

## Deployment profiles

Run the production base with exactly one overlay. Use an isolated Compose project and its own secrets, TLS identities, backup location and persistent database volume for each installation.

```bash
cd rebuild
docker compose --env-file /etc/schedora/deployment.env \
  -f compose.production.yaml -f compose.saas.yaml up --build --wait
# Or use compose.on-premise.yaml and explicitly set SCHEDORA_UNIVERSITY_ID.
```

In SaaS, authorized accounts can belong to multiple institutions, with tenant-scoped service operations and PostgreSQL RLS. On-premise pins APIs and solver workers to one university UUID. Provision that university before creating institutional accounts. Academic operations, including the CP-SAT worker, run locally. Only the HTTPS Caddy edge has a public bind option. PostgreSQL uses a separate internal network and SCRAM over TLS. Use HTTPS at the browser origin, mount verified leaf/key files at the edge, mount the PostgreSQL CA and configure every DSN with `sslmode=verify-full` and `sslrootcert=/run/secrets/postgres_ca`. The postgres certificate must identify the Compose DNS name `postgres`. Do not share the database container socket.

Copy the setting names from `rebuild/.env.production.example` into an operator-owned configuration file outside Git. Keep the corresponding secret files outside Git as well. See the production Compose `secrets` mapping for filenames. Use a generated Fernet key for MFA and a metrics bearer secret of at least 32 characters. For relays that require SMTP authentication set the user and container file path `/run/secrets/smtp_password`. Account email requires a reachable STARTTLS relay. Process-level settings and database privilege mismatches fail startup. Runtime containers never mount owner credentials. Restrict host secret access to the deployment operator and container users that require each file. Put persistent PostgreSQL, monitoring and recovery directories on encrypted storage with host-level access controls. Verify filesystem encryption through the host's supported storage tooling.

### Upgrade and rollback

Record release source commit, image digests, database migration head, profile and nonsecret configuration references. Verify the encrypted pre-upgrade backup before rollout and rehearse the revision against an isolated restore. Stop ingress and workers for changes requiring downtime. Deploy migration and runtime privilege provisioning using the Compose `migrate` service before accepting traffic; return traffic only after HTTPS readiness and a scoped academic smoke test succeed. Rotate infrastructure credentials independently of application secrets. Preserve the MFA key version associated with the encrypted database for controlled recovery.

Roll back incompatible or destructive changes by restoring the pre-upgrade archive to a clean cluster and redeploying matching application artifacts. Apply an Alembic downgrade only on a verified copy if compatible with retained records. Phase 22's downgrade refuses to erase retention history. Preserve the failed deployment and decision evidence according to approved recovery procedures.

## Backup, verification and restore

The database contains authoritative academic, identity, approval, publication, solver, validation and audit evidence. The workbook import error reports store issue rows in PostgreSQL. Their XLSX is reconstructed on request. Original uploaded workbooks and generated exports are transient. Production account messages go to STARTTLS SMTP, so the development mail spool is outside recovery. Existing releases have no durable object bucket or attachment filesystem. Qualify new durable storage against the backup procedure before making it authoritative.

Build the tool using `docker build -t schedora-recovery rebuild/ops`. Run with encrypted host storage mounted for archives and audit output, private temporary scratch (e.g. `--read-only --tmpfs /tmp:rw,noexec,nosuid,mode=0700,uid=999,gid=999`, matching the container's actual user) sized for both dump and archive, and a distinct local metrics directory. Give one backup operator access to a PostgreSQL role with SELECT on all application tables and sequences and BYPASSRLS for the full cluster logical export. Grant no application writes. Do not mount that role in the API. Use a protected `PGPASSFILE` (0600), verified libpq TLS, and the installation's PostgreSQL network for online commands. Run restore as the dedicated owner in a fresh cluster. Verify and expire need no database credentials. Schedule backups and retention via the institution's existing automation only after approval.

```bash
# Example arguments after mounting required files in the recovery container
backup /backups/schedora-<UTC>.age --recipients /keys/recipients --release <git-commit> --profile saas
verify /backups/schedora-<UTC>.age --identity /keys/identity
restore /backups/schedora-<UTC>.age --identity /keys/identity --confirm-database schedora
expire /backups --identity /keys/identity --days <approved-days> --approval <approval-id> --audit /audit/retention.jsonl
```

Generate and protect age private keys separately from the archive and database. Only the public recipients file is required for backup. Backups are encrypted before becoming visible, with an authenticated archive, a SHA-256 dump checksum and an exported PostgreSQL snapshot timestamp. Record the signed release artifact and configuration versions in the deployment ledger alongside the encrypted archive. Preserve versioned encryption keys separately under authorized escrow. For retention, review the dry run, repeat with `--apply` after approval, and preserve the operator audit file. Restrict write access to one backup/retention controller per archive directory. An interrupted expiry produces a started audit event that requires reconciliation. Never run the retention tool during a legal hold.

For recovery, prepare a clean PostgreSQL cluster on encrypted storage with matching major version, no application connections and fresh TLS material. Create the named database roles from the installation's access-control inventory before running restore. Assign runtime credentials through your secret manager. The dump preserves object ACLs, including explicit revocations of PUBLIC access. PostgreSQL cluster-wide roles, passwords and role memberships are provisioned from the access-control inventory. Verify archive integrity and the dump inventory, then restore in a single transaction using the explicit database confirmation. Use only archives from trusted backup custody. Run migrations and verify runtime provisioning, database grants and retention access. Restore the matching external MFA and delivery secret references, validate login, scoped data, published reports and workbook error downloads, and reconcile queued work and notification state before traffic reopens. Snapshot-based logical backup does not include continuous WAL/PITR.

## Monitoring and privacy

Add `compose.monitoring.yaml` for Prometheus, the node-exporter textfile collector and provisioned Grafana. Mount a separate Grafana bootstrap password. Grafana listens on loopback. Use an approved secure tunnel or access proxy for remote operators. The API metrics path is bearer-authenticated internally and blocked at the public edge. The worker and textfile endpoints remain on the internal monitoring network. Supply `--metrics-dir` to recovery operations. Gauge timestamps refer to the last run per operation. Scrape health, latency and error rates, database readiness, persisted job and notification states, solver time by outcome, worker recovery, storage failures and recovery status. Bind alert routing and staleness thresholds to approved institutional targets. Logs carry validated correlation IDs. Metrics labels use route templates, status classes and fixed operational categories.

Scheduled maintenance cleanup is opt-in. Existing session and artifact expiry still controls whether records can be used. To execute approved cleanup, give a separate maintenance identity only `EXECUTE ON FUNCTION public.ops_expire(text, integer, text, integer)`. Pass one allowed resource, the approved grace period in seconds, the policy decision reference and a batch size of 1–10000. The function only removes records past their existing expiry plus grace, and records the database login, policy reference, cutoff and removed count atomically in `ops_retention_runs`. Eligible resources are `sessions`, `password_recovery`, `workbook_reports`, `bulk_previews` and `scenarios`. Schedule and approval evidence are outside automated deletion. Coordinate this job and backup expiry with legal holds and release approval.

## Executable drill

Run `python rebuild/ops/drill.py <existing-artifact-directory>` from the repository root with Docker Desktop or Docker Engine. The drill uses isolated Compose projects, a disposable CA and synthetic records. It writes timing and count evidence to `phase22-drill.json`. The observed data-loss window is measured from the exported PostgreSQL snapshot to the artificial incident marker. The reported recovery time includes clean cluster setup, restore and application-level validation. Neither measurement is an institutional RPO or RTO.

The Phase 22 drill recorded 0.367 s for backup, 1.729 s for the restore command, 26.828 s from clean cluster startup through application verification and a 4.169 s synthetic data-loss window. Both profiles produced the same student schedule content and each persisted a `FEASIBLE` worker run. The recovered database contained seven accounts and seven grants, one snapshot, four schedule revisions, two scheduling jobs and one recorded worker attempt, one presidential submission and decision, one publication and one workbook error report. The verification matched restored data against source fingerprints, compared the archived workbook sheet to its regenerated download and confirmed the runtime could not execute the retention function.
