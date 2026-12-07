# Schedora development workflow

Schedora is an intelligent scheduling and decision support platform.

- Product name: Schedora
- Tagline: Complex Constraints. Simple Schedules.
- Description: Intelligent Scheduling & Decision Support Platform.
- Official repository: https://github.com/f7e7/Schedora
- Remote: `origin`
- Default branch: `main`

These Git requirements are mandatory for all development phases. Preserve
them whenever this file is updated.

## Before every development phase

1. Verify the current repository and the `origin` fetch and push URLs.
2. Check the current branch and working tree, including staged and untracked files.
3. Fetch the latest remote changes.
4. For Rebuild work, use `codex/schedora-rebuild`, compare with the legacy `origin/main` baseline, and synchronize with `origin/codex/schedora-rebuild`. Use a fast-forward when possible and resolve divergence without rewriting remote history or losing local work.
5. Read the existing project documentation and [development progress](DEVELOPMENT_PROGRESS.md).
6. Preserve unrelated user changes.

## After every successfully completed development phase

1. Review all implemented changes.
2. Run relevant unit, integration, and regression tests.
3. Run linting, formatting, and type checking.
4. Verify the phase acceptance criteria.
5. Update [DEVELOPMENT_PROGRESS.md](DEVELOPMENT_PROGRESS.md).
6. Update relevant documentation.
7. Review `git diff` and `git status`.
8. Check for secrets, credentials, sensitive data, and unintended files.
9. Stage only reviewed changes belonging to the current phase.
10. Create a meaningful Git commit using the convention below.
11. Push Rebuild commits to `origin/codex/schedora-rebuild`. Do not push Rebuild commits to `main`. Follow configured branch protection.
12. Verify that the remote repository contains the phase commit.
13. Report the commit hash, commit message, branch, push status, test results, and remaining issues.

## Commit convention

Use Conventional Commits with the two-digit phase number in the scope.

- `chore(phase-00): initialize Schedora repository`
- `docs(phase-01): define product requirements`
- `feat(phase-02): establish application architecture`
- `feat(phase-03): implement academic domain models`
- `feat(phase-06): implement Excel import and export`
- `feat(phase-11): implement CP-SAT scheduling engine`
- `feat(phase-15): implement minimum-change recommendations`
- `test(phase-23): complete quality and security verification`
- `chore(phase-24): prepare production deployment`

## Git safety

- Never force push or rewrite remote commit history.
- Never delete remote branches without explicit authorization.
- Never commit secrets, API keys, passwords, access tokens, or real university personal data.
- Never commit actual `.env` files, database dumps, uploaded university spreadsheets, logs, dependency directories, or generated build artifacts.
- Maintain a comprehensive `.gitignore` and a tracked `.env.example` with safe placeholder values.
- Never disable tests or bypass quality gates to complete a push.
- Never overwrite unrelated user changes.
- Claim a successful push only after verifying that the remote contains the phase commit.
- Follow required pull requests and configured branch protection.
- If authentication, network access, merge conflicts, or permissions prevent pushing, report the exact blocker.
- If a phase fails its quality gate, preserve the work locally, report the failure, and keep the changes off `main`.

## Progress records

For each phase, record its number and title, implementation status, completed
features, modified modules, test results, acceptance criteria status, known
limitations, remaining tasks, commit hash, and push status. A phase entry
committed with the phase can identify its commit by a unique Git history
lookup and give a command to verify its presence on the dedicated rebuild remote branch.

## Mandatory engineering principles

- Use PostgreSQL as the single source of truth.
- Route manual forms, Excel imports, and external API writes through shared validation services.
- Model the entire academic semester.
- Never silently violate hard constraints, reduce required academic contact hours to obtain feasibility, or assign an unqualified professor.
- Use mathematical constraint programming as the primary scheduler. Never use an LLM as the primary scheduling solver. Core functionality must work without external AI APIs.
- Verify every proposed corrective action mathematically against the applicable scheduling model and independently validate the resulting schedule.
- Claim optimality or minimality only with proof for the stated model, objective, and scope. Distinguish proven infeasibility from timeout and other inconclusive outcomes.
- Require approval for institutional changes.
- Independently validate every schedule before publication.
- Never fabricate test results, scheduling results, or performance benchmarks.
- Require real-world pilot validation before claiming production readiness.

## Implementation contract for subsequent phases

Apply these steps alongside the mandatory Git workflow above.

1. Inspect existing code and documentation.
2. Identify dependencies and affected modules.
3. Implement complete working functionality.
4. Add unit, integration, and regression tests.
5. Run relevant tests, linting, and type checking.
6. Verify acceptance criteria.
7. Update documentation and development progress.
8. Report actual results, unresolved issues, and technical decisions.
9. Do not mark incomplete features as complete.
10. Stop at each phase boundary. Resolve blocking defects before proceeding.
