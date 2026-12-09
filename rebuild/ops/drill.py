"""Verify two disposable Compose profiles and recover a verified copy to a clean cluster."""

import json
import os
import ssl
import subprocess
import tempfile
import time
from datetime import datetime
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
from uuid import NAMESPACE_URL, uuid4, uuid5
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
DEV_IMAGE = "schedora-phase22-fixture"
OPS_IMAGE = "schedora-phase22-recovery"
CODE = "demo-operations-drill"
TENANT = str(uuid5(uuid5(NAMESPACE_URL, "schedora:rebuild:synthetic-academic-v1"), CODE))
TABLES = (
    "universities",
    "professors",
    "auth_accounts",
    "identity_grants",
    "identity_audit",
    "semester_snapshots",
    "schedule_revisions",
    "scheduling_jobs",
    "scheduling_attempts",
    "scheduling_alternatives",
    "presidential_submissions",
    "presidential_decisions",
    "schedule_publications",
    "academic_workbook_reports",
)


def docker(*args, output=False, env=None, check=True, input_text=None):
    return subprocess.run(
        ["docker", *args],
        check=check,
        cwd=ROOT,
        env=env,
        text=True,
        encoding="utf-8",
        input=input_text,
        stdout=subprocess.PIPE if output else None,
    )


def run(directory):
    name = "schedora-drill-" + uuid4().hex[:8]
    projects = []
    with tempfile.TemporaryDirectory() as external:
        scratch = Path(external)
        docker("build", "-t", DEV_IMAGE, str(ROOT / "backend"))
        docker("build", "-t", OPS_IMAGE, str(ROOT / "ops"))
        docker(
            "run",
            "--rm",
            "-v",
            f"{scratch}:/drill",
            "-v",
            f"{ROOT / 'ops' / 'drill_secrets.py'}:/setup.py:ro",
            DEV_IMAGE,
            "python",
            "/setup.py",
        )
        # age private identity stays in the disposable recovery directory.
        docker(
            "run",
            "--rm",
            "--user",
            "0",
            "-v",
            f"{scratch}:/drill",
            "--entrypoint",
            "age-keygen",
            OPS_IMAGE,
            "-o",
            "/drill/identity",
        )
        recipients = docker(
            "run",
            "--rm",
            "--user",
            "0",
            "-v",
            f"{scratch}:/drill",
            "--entrypoint",
            "age-keygen",
            OPS_IMAGE,
            "-y",
            "/drill/identity",
            output=True,
        ).stdout
        (scratch / "recipients").write_text(recipients, encoding="ascii")
        metrics = scratch / "metrics"
        metrics.mkdir()

        def project(suffix, mode, port, monitoring=False):
            project_name = name + "-" + suffix
            flags = [
                "compose",
                "-p",
                project_name,
                "-f",
                "compose.production.yaml",
                "-f",
                f"compose.{mode}.yaml",
            ]
            if monitoring:
                flags += ["-f", "compose.monitoring.yaml"]
            env = {
                **os.environ,
                "SCHEDORA_SECRETS_DIR": str(scratch),
                "SCHEDORA_AUTH_ORIGIN": f"https://127.0.0.1:{port}",
                "SCHEDORA_TLS_HOST": "127.0.0.1",
                "SCHEDORA_HTTPS_PORT": str(port),
                "SCHEDORA_SMTP_HOST": "smtp.example.invalid",
                "SCHEDORA_SMTP_SENDER": "drill@example.invalid",
                "SCHEDORA_UNIVERSITY_ID": TENANT,
                "SCHEDORA_BACKEND_IMAGE": name + "-backend",
                "SCHEDORA_FRONTEND_IMAGE": name + "-frontend",
                "SCHEDORA_RECOVERY_METRICS_DIR": str(metrics),
                "SCHEDORA_GRAFANA_PORT": "18300",
            }
            projects.append((flags, env))
            return project_name, flags, env

        def compose(project, *args, **kwargs):
            return docker(*project[1], *args, env=project[2], **kwargs)

        def psql(project, query):
            return compose(
                project,
                "exec",
                "-T",
                "postgres",
                "psql",
                "-XAtq",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                "schedora_owner",
                "-d",
                "schedora",
                "-c",
                query,
                output=True,
            ).stdout.strip()

        def request(project, path, body=None, cookie=None):
            origin = project[2]["SCHEDORA_AUTH_ORIGIN"]
            headers = {"Origin": origin}
            if body is not None:
                headers["Content-Type"] = "application/json"
            if cookie is not None:
                headers["Cookie"] = cookie
            req = Request(origin + path, json.dumps(body).encode() if body else None, headers)
            return urlopen(
                req,
                context=ssl.create_default_context(cafile=scratch / "postgres-ca.pem"),
                timeout=15,
            )

        def fixture(project):
            payload = docker(
                "run",
                "--rm",
                "--network",
                project[0] + "_database",
                "-v",
                f"{scratch}:/run/secrets:ro",
                "-e",
                "SCHEDORA_DATABASE_URL_FILE=/run/secrets/owner-database-url",
                "-e",
                "SCHEDORA_RUNTIME_DATABASE_URL_FILE=/run/secrets/runtime-database-url",
                "-e",
                f"SCHEDORA_BROWSER_UNIVERSITY_CODE={CODE}",
                "-e",
                "SCHEDORA_OPERATIONS_DRILL=1",
                "-e",
                "SCHEDORA_SEED_BROWSER=1",
                DEV_IMAGE,
                "python",
                "tests/browser_fixture.py",
                output=True,
            ).stdout
            return json.loads(payload.splitlines()[-1])

        def metric(project, query):
            output = compose(
                project,
                "exec",
                "-T",
                "prometheus",
                "wget",
                "-qO-",
                "http://127.0.0.1:9090/api/v1/query?query=" + quote(query, safe=""),
                output=True,
            ).stdout
            values = json.loads(output)["data"]["result"]
            return {item["metric"].get("job", ""): item["value"][1] for item in values}

        def academic_result(project, data):
            with request(
                project,
                "/api/v1/auth/login",
                {"email": data["studentEmail"], "password": data["password"]},
            ) as response:
                cookie = response.headers["Set-Cookie"].split(";", 1)[0]
            base = f"/api/v1/universities/{TENANT}/semesters/{data['semester']}"
            path = base + f"/scheduling/reports?kind=student&revision_id={data['revision']}"
            with request(project, path, cookie=cookie) as response:
                result = json.load(response)
            assert result
            return result

        def verify_worker(project, data):
            with request(
                project,
                "/api/v1/auth/login",
                {"email": data["ownerEmail"], "password": data["password"]},
            ) as response:
                cookie = response.headers["Set-Cookie"].split(";", 1)[0]
            base = f"/api/v1/universities/{TENANT}/semesters/{data['semester']}/scheduling"
            deadline = time.monotonic() + 50
            while time.monotonic() < deadline:
                with request(
                    project, base + "/jobs/" + data["workerJob"], cookie=cookie
                ) as response:
                    job = json.load(response)
                if job["state"] == "finished":
                    assert job["result"]["outcome"] in {"OPTIMAL", "FEASIBLE"}, job["result"][
                        "outcome"
                    ]
                    return job["result"]["outcome"]
                time.sleep(1)
            raise AssertionError("durable solver worker did not finish")

        def exported_errors(project, data):
            with request(
                project,
                "/api/v1/auth/login",
                {"email": data["ownerEmail"], "password": data["password"]},
            ) as response:
                cookie = response.headers["Set-Cookie"].split(";", 1)[0]
            path = f"/api/v1/universities/{TENANT}/admin/excel/reports/{data['workbookReport']}"
            with request(project, path, cookie=cookie) as response:
                with ZipFile(BytesIO(response.read())) as workbook:
                    return workbook.read("xl/worksheets/sheet1.xml")

        def recovery(project, args, check=True):
            return docker(
                "run",
                "--rm",
                "--user",
                "0",
                "--network",
                project[0] + "_database",
                "--read-only",
                "--tmpfs",
                "/tmp:rw,noexec,nosuid,mode=0700",
                "-v",
                f"{scratch}:/drill",
                "-e",
                "PGHOST=postgres",
                "-e",
                "PGDATABASE=schedora",
                "-e",
                "PGUSER=schedora_owner",
                "-e",
                "PGSSLMODE=verify-full",
                "-e",
                "PGSSLROOTCERT=/drill/postgres-ca.pem",
                "--entrypoint",
                "sh",
                OPS_IMAGE,
                "-ec",
                "install -m 0600 /drill/pgpass /tmp/pgpass; export PGPASSFILE=/tmp/pgpass; "
                'exec python3 /opt/schedora/recovery.py --metrics-dir /drill/metrics "$@"',
                "recovery",
                *args,
                output=True,
                check=check,
            )

        try:
            saas = project("saas", "saas", 18443, monitoring=True)
            on_premise = project("onprem", "on-premise", 18444)
            clean = project("restore", "saas", 18445)
            fixtures = []
            for profile in (saas, on_premise):
                build = "--build" if profile == saas else "--no-build"
                compose(profile, "up", build, "--wait", "--wait-timeout", "180")
                with request(profile, "/api/v1/health/ready") as response:
                    assert response.status == 200
                try:
                    request(profile, "/internal/metrics").close()
                except HTTPError as error:
                    assert error.code == 404
                else:
                    raise AssertionError("metrics exposed through the public edge")
                fixtures.append(fixture(profile))
            results = [
                academic_result(profile, data)
                for profile, data in zip((saas, on_premise), fixtures, strict=True)
            ]
            assert all(
                data["courseTitle"] in json.dumps(result, ensure_ascii=False)
                for result, data in zip(results, fixtures, strict=True)
            )
            fields = (
                "course",
                "section",
                "room",
                "starts_at",
                "ends_at",
                "minutes",
                "component_kind",
            )
            assert [tuple(row[field] for field in fields) for row in results[0]["rows"]] == [
                tuple(row[field] for field in fields) for row in results[1]["rows"]
            ]
            outcomes = [
                verify_worker(profile, data)
                for profile, data in zip((saas, on_premise), fixtures, strict=True)
            ]
            workbook = exported_errors(saas, fixtures[0])
            fingerprint = " UNION ALL ".join(
                f"SELECT '{table}',count(*),md5(coalesce(string_agg(to_jsonb(t)::text, '' "
                f"ORDER BY to_jsonb(t)::text),'')) FROM {table} t"
                for table in TABLES
            )
            expected = psql(saas, fingerprint)
            path = "/drill/schedora-disposable.age"
            backup = json.loads(
                recovery(
                    saas,
                    [
                        "backup",
                        path,
                        "--recipients",
                        "/drill/recipients",
                        "--release",
                        "phase22-drill",
                        "--profile",
                        "saas",
                    ],
                ).stdout
            )
            recovery(saas, ["verify", path, "--identity", "/drill/identity"])
            preview = json.loads(
                recovery(
                    saas,
                    [
                        "expire",
                        "/drill",
                        "--identity",
                        "/drill/identity",
                        "--days",
                        "1",
                        "--approval",
                        "synthetic-drill",
                        "--audit",
                        "/drill/retention.jsonl",
                    ],
                ).stdout
            )
            assert preview["eligible"] == [] and not (scratch / "retention.jsonl").exists()
            corrupt = scratch / "corrupt.age"
            content = (scratch / "schedora-disposable.age").read_bytes()
            corrupt.write_bytes(content[:-1] + bytes([content[-1] ^ 1]))
            assert (
                recovery(
                    saas,
                    ["verify", "/drill/corrupt.age", "--identity", "/drill/identity"],
                    check=False,
                ).returncode
                != 0
            )
            psql(saas, "CREATE TABLE disposable_post_backup_marker (id integer)")
            incident = datetime.fromisoformat(psql(saas, "SELECT clock_timestamp()"))
            start = time.monotonic()
            compose(clean, "up", "--wait", "postgres")
            psql(clean, "CREATE ROLE schedora_runtime LOGIN NOINHERIT")
            runtime = urlsplit((scratch / "runtime-database-url").read_text()).password
            compose(
                clean,
                "exec",
                "-T",
                "postgres",
                "psql",
                "-X",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                "schedora_owner",
                "-d",
                "schedora",
                "-c",
                r"\password schedora_runtime",
                input_text=f"{runtime}\n{runtime}\n",
            )
            restored = json.loads(
                recovery(
                    clean,
                    [
                        "restore",
                        path,
                        "--identity",
                        "/drill/identity",
                        "--confirm-database",
                        "schedora",
                    ],
                ).stdout
            )
            assert psql(clean, fingerprint) == expected
            assert (
                psql(
                    clean,
                    """
                SELECT has_function_privilege(
                    'schedora_runtime', 'ops_expire(text,integer,text,integer)', 'EXECUTE'
                )
            """,
                )
                == "f"
            )
            assert psql(clean, "SELECT to_regclass('disposable_post_backup_marker')") == ""
            compose(clean, "up", "--no-build", "--wait", "--wait-timeout", "120")
            assert academic_result(clean, fixtures[0]) == results[0]
            assert exported_errors(clean, fixtures[0]) == workbook
            recovery_seconds = round(time.monotonic() - start, 3)
            scrape_deadline = time.monotonic() + 40
            while time.monotonic() < scrape_deadline:
                up = metric(saas, "up")
                if (
                    all(
                        up.get("schedora-" + suffix) == "1"
                        for suffix in ("api", "worker", "recovery")
                    )
                    and metric(saas, "schedora_database_scrape_up").get("schedora-api") == "1"
                    and metric(saas, 'schedora_recovery_last_success{operation="backup"}').get(
                        "schedora-recovery"
                    )
                    == "1"
                ):
                    break
                time.sleep(2)
            else:
                raise AssertionError(
                    "Prometheus did not observe all recovery and application targets"
                )
            evidence = {
                "backup_seconds": backup["seconds"],
                "restore_command_seconds": restored["seconds"],
                "clean_cluster_and_verification_seconds": recovery_seconds,
                "profile_worker_outcomes": outcomes,
                "observed_loss_window_seconds": round(
                    (incident - datetime.fromisoformat(backup["captured_at"])).total_seconds(), 3
                ),
                "restored_counts": {
                    line.split("|")[0]: int(line.split("|")[1]) for line in expected.splitlines()
                },
            }
            (directory / "phase22-drill.json").write_text(json.dumps(evidence, indent=2))
            print(json.dumps(evidence, indent=2))
        except Exception:
            for flags, env in projects:
                docker(*flags, "logs", "--tail", "20", env=env, check=False)
            raise
        finally:
            for flags, env in reversed(projects):
                docker(*flags, "down", "-v", "--remove-orphans", env=env, check=False)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact_directory", type=Path)
    run(parser.parse_args().artifact_directory.resolve())
