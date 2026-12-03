-- Run after migrations as schema owner. Provision both LOGIN roles before running this file.
BEGIN;
ALTER ROLE schedora_api NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT;
ALTER ROLE schedora_worker NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO schedora_api, schedora_worker;

GRANT SELECT, INSERT ON universities TO schedora_api;
GRANT SELECT ON courses, departments, faculties, campuses, students, professors,
    sections, session_components, offerings, schedule_versions, schedule_assignments,
    assignment_instructors, section_enrollments, component_audiences, group_members,
    subgroup_members, publication_records, validation_reports TO schedora_api;

GRANT SELECT ON identity_accounts TO schedora_api;
GRANT INSERT (id, email, password_hash, active, mfa_secret, mfa_last_counter,
    pending_mfa_secret, pending_mfa_expires_at) ON identity_accounts TO schedora_api;
GRANT UPDATE (password_hash, mfa_secret, mfa_last_counter, pending_mfa_secret,
    pending_mfa_expires_at) ON identity_accounts TO schedora_api;
GRANT SELECT, INSERT, UPDATE ON identity_sessions, identity_password_recoveries,
    tenant_memberships, tenant_role_grants, tenant_invitations, tenant_privacy TO schedora_api;
GRANT SELECT ON identity_oidc_subjects TO schedora_api;
GRANT SELECT, INSERT ON tenant_files, tenant_identity_audit TO schedora_api;
GRANT SELECT, INSERT, UPDATE ON background_jobs TO schedora_api;
GRANT SELECT, UPDATE ON background_jobs TO schedora_worker;
COMMIT;
