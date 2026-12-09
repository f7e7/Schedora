"""Measure a synthetic published semester on a disposable loopback Compose stack."""

import argparse
import json
import math
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener
from uuid import uuid4


def percentile(samples, ratio):
    return round(sorted(samples)[math.ceil(len(samples) * ratio) - 1], 3)


class User:
    def __init__(self, base, email, password):
        self.base = base
        self.client = build_opener(HTTPCookieProcessor(CookieJar()))
        self.csrf = ""
        result = self.json("/auth/login", {"email": email, "password": password})
        self.csrf = result["csrf_token"]

    def request(self, path, body=None, headers=None):
        req = Request(
            self.base + "/api/v1" + path,
            json.dumps(body).encode() if body is not None else None,
            {
                "Origin": self.base,
                "Content-Type": "application/json",
                "X-CSRF-Token": self.csrf,
                **(headers or {}),
            },
        )
        with self.client.open(req, timeout=30) as response:
            return response.read()

    def json(self, path, body=None, headers=None):
        return json.loads(self.request(path, body, headers))


def command(*args):
    return subprocess.check_output(args, text=True, encoding="utf-8").strip()


def db_stats(container):
    rows = command(
        "docker",
        "exec",
        container,
        "psql",
        "-XAtq",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        "schedora_rebuild",
        "-d",
        "schedora_rebuild",
        "-c",
        """SELECT row_to_json(s) FROM (
            SELECT xact_commit, xact_rollback, blks_hit, blks_read, tup_returned, tup_fetched
            FROM pg_stat_database WHERE datname=current_database()
        ) s""",
    )
    return json.loads(rows)


def measure(base, fixture, project, requests_per_user=20):
    db = project + "-postgres-1"
    api = project + "-api-1"
    worker = project + "-solver-worker-1"
    term = fixture["semester"]
    university = fixture["university"]
    tenant = f"/universities/{university}"
    scheduling = tenant + f"/semesters/{term}/scheduling"
    accounts = fixture["dashboardAccounts"]
    roles = (
        "university_admin",
        "education_manager",
        "faculty_manager",
        "department_manager",
        "scheduling_operator",
        "professor",
        "student",
        "auditor",
    )
    sessions = [(role, User(base, accounts[role], fixture["password"])) for role in roles]
    operator = next(user for role, user in sessions if role == "scheduling_operator")
    student = next(user for role, user in sessions if role == "student")
    owner = next(user for role, user in sessions if role == "university_admin")
    report_path = (
        scheduling
        + "/reports?"
        + urlencode({"kind": "student", "revision_id": fixture["revision"]})
    )
    report = student.json(report_path)
    release_job = owner.json(scheduling + "/jobs/" + fixture["releaseJob"])
    assert release_job["result"]["outcome"] == "OPTIMAL"
    publication = owner.json(scheduling + "/publications")
    current = next(row for row in publication["history"] if row["id"] == publication["active_id"])
    assert current["revision_id"] == fixture["revision"] == report["revision_id"]
    proposals = owner.json(scheduling + "/governance/submissions")
    proposal = next(row for row in proposals if row["id"] == current["submission_id"])
    assert proposal["round_id"] == release_job["id"] and proposal["status"] == "approve"
    snapshot = operator.json(scheduling + "/snapshots", {})
    inputs = snapshot["inputs"]
    db_before = db_stats(db)

    def group(pair):
        role, user = pair
        path = tenant + f"/dashboards/{role}?semester_id={term}"
        timings = []
        for _ in range(requests_per_user):
            start = time.monotonic()
            payload = user.json(path)
            timings.append((time.monotonic() - start) * 1000)
            assert payload["university_id"] == university and payload["semester_id"] == term
        return timings

    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=len(roles)) as pool:
        submitted = [pool.submit(group, pair) for pair in sessions]
        usage = [
            json.loads(line)
            for line in command(
                "docker", "stats", "--no-stream", "--format", "{{json .}}", api, worker, db
            ).splitlines()
        ]
        latencies = [item for future in submitted for item in future.result()]
    elapsed = round(time.monotonic() - started, 3)
    time.sleep(1.2)  # PostgreSQL publishes cumulative statistics asynchronously.
    db_after = db_stats(db)

    def enqueue(payload):
        return operator.json(scheduling + "/jobs", payload, {"Idempotency-Key": uuid4().hex})

    def observe(label, expected):
        deadline = time.monotonic() + 55
        while time.monotonic() < deadline:
            current = operator.json(scheduling + "/jobs/" + expected["id"])
            if current["state"] == "finished":
                created, start, end = (
                    datetime.fromisoformat(current[key])
                    for key in ("created_at", "started_at", "completed_at")
                )
                result = current["result"]
                return {
                    "label": label,
                    "outcome": result["outcome"],
                    "engine": result["solver_version"],
                    "queue_seconds": (start - created).total_seconds(),
                    "elapsed_seconds": (end - start).total_seconds(),
                    "alternatives": len(current["alternatives"]),
                    "proof_tiers": sum(bool(item["proven"]) for item in result.get("tiers", [])),
                    "validated_alternatives": sum(
                        operator.json(scheduling + "/revisions/" + item["revision_id"])[
                            "validation"
                        ]["valid"]
                        for item in current["alternatives"]
                    ),
                    "scores": len(
                        [item for item in current["alternatives"] if item["match_score"]]
                    ),
                }
            time.sleep(0.25)
        raise TimeoutError("Durable solver job did not finish in the observation window")

    configuration = {
        "grid_minutes": 60,
        "time_limit_seconds": 25,
        "max_candidates": 10000,
        "optimization": {"alternatives": 2, "minimum_difference": 1},
    }
    payload = {"snapshot_id": snapshot["id"], "configuration": configuration}
    job = observe("full term with lexicographic optimization", enqueue(payload))
    project_label = command(
        "docker",
        "inspect",
        "--format",
        '{{index .Config.Labels "com.docker.compose.project"}}',
        worker,
    )
    if project_label != project or project != "schedora-phase23":
        raise ValueError("Worker recovery is restricted to the disposable Phase 23 project")
    command("docker", "stop", "--time", "3", worker)
    try:
        waiting = enqueue(payload)
        current = operator.json(scheduling + "/jobs/" + waiting["id"])
        assert current["state"] == "queued" and current["attempts"] == 0
    finally:
        command("docker", "start", worker)
    recovered = observe("durable queue across worker restart", waiting)
    assert recovered["outcome"] == job["outcome"]

    instructor = next(user for role, user in sessions if role == "professor")
    second = fixture["availabilityUniversity"]
    second_term = fixture["availabilitySemester"]
    second_base = f"/universities/{second}/semesters/{second_term}/scheduling"
    forbidden = {
        "cross_tenant_dashboard": (student, f"/universities/{second}/dashboards/student", None),
        "forged_snapshot": (instructor, second_base + "/snapshots/" + snapshot["id"], None),
        "forged_revision": (instructor, second_base + "/revisions/" + fixture["revision"], None),
        "forged_personal_report": (
            instructor,
            second_base
            + "/reports?"
            + urlencode({"kind": "instructor", "revision_id": fixture["revision"]}),
            None,
        ),
        "other_role_job": (student, scheduling + "/jobs/" + waiting["id"], None),
        "other_role_file": (
            student,
            tenant + "/admin/excel/reports/" + fixture["workbookReport"],
            None,
        ),
        "other_role_notifications": (
            student,
            scheduling + "/publications/notification-status",
            None,
        ),
        "audit": (student, tenant + "/audit", None),
        "foreign_export": (
            instructor,
            second_base + "/reports/exports",
            {
                "kind": "instructor",
                "format": "xlsx",
                "revision_id": fixture["revision"],
            },
        ),
    }
    denials = {}
    for label, (user, path, body) in forbidden.items():
        try:
            user.request(path, body)
        except HTTPError as error:
            assert error.code == 404, (label, error.code)
            assert json.loads(error.read())["code"] == "not_found"
            denials[label] = error.code
        else:
            raise AssertionError(f"Unexpected authorization for {label}")
    exports = {}
    for kind in ("xlsx", "pdf", "csv", "json", "ics"):
        samples = []
        for _ in range(3):
            start = time.monotonic()
            payload = student.request(
                scheduling + "/reports/exports",
                {"kind": "student", "format": kind, "revision_id": fixture["revision"]},
            )
            samples.append((time.monotonic() - start) * 1000)
        exports[kind] = {"p50_ms": percentile(samples, 0.50), "bytes": len(payload)}
    return {
        "method": "loopback HTTP through the same-origin frontend proxy",
        "dataset": {
            "obligations": len(inputs["obligations"]),
            "components": len(inputs["components"]),
            "spaces": len(inputs["spaces"]),
            "personal_meetings": len(report["rows"]),
            "policy_revisions": len(inputs.get("policies", [])),
        },
        "workload": {
            "users": len(roles),
            "requests": len(latencies),
            "elapsed_seconds": elapsed,
            "p50_ms": percentile(latencies, 0.50),
            "p95_ms": percentile(latencies, 0.95),
            "p99_ms": percentile(latencies, 0.99),
        },
        "db_cumulative_delta": {key: db_after[key] - db_before[key] for key in db_before},
        "container_sample": [
            {"container": row["Name"], "cpu": row["CPUPerc"], "memory": row["MemUsage"]}
            for row in usage
        ],
        "solver_configuration": configuration,
        "release_lineage": {
            "solver_outcome": release_job["result"]["outcome"],
            "alternatives": len(release_job["alternatives"]),
            "approval": proposal["status"],
            "active_publication": True,
            "authorized_report": True,
        },
        "job": job,
        "worker_restart": recovered,
        "exports": exports,
        "denials": denials,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base")
    parser.add_argument("fixture", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--project", default="schedora-phase23")
    args = parser.parse_args()
    if urlsplit(args.base).hostname not in {"127.0.0.1", "localhost"}:
        parser.error("Use a disposable local stack")
    result = measure(args.base, json.loads(args.fixture.read_text(encoding="utf-8")), args.project)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
