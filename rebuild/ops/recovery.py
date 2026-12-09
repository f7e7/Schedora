"""Offline backup and recovery commands. All database credentials come from libpq."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path


def command(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sql(query):
    return command(
        "psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-c", query, text=True, capture_output=True
    ).stdout.strip()


def backup(args, scratch):
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", args.release):
        raise ValueError("use a non-secret release identifier")
    dump = scratch / "database.dump"
    with subprocess.Popen(
        ["psql", "-XAtq", "-v", "ON_ERROR_STOP=1"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as connection:
        try:
            connection.stdin.write(
                "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\n"
                "SELECT pg_export_snapshot() || '|' || clock_timestamp();\n"
            )
            connection.stdin.flush()
            snapshot, captured = connection.stdout.readline().strip().split("|", 1)
            command("pg_dump", "-Fc", "--no-owner", "--snapshot", snapshot, "-f", dump)
        finally:
            connection.stdin.close()
    metadata = {
        "version": 1,
        "captured_at": datetime.fromisoformat(captured).isoformat(),
        "database": sql("SELECT current_database()"),
        "sha256": digest(dump),
        "release": args.release,
        "profile": args.profile,
        "storage": "postgresql",
    }
    manifest = scratch / "manifest.json"
    manifest.write_text(json.dumps(metadata), encoding="utf-8")
    archive = scratch / "archive.tar"
    with tarfile.open(archive, "w") as package:
        for path in (manifest, dump):
            package.add(path, arcname=path.name)
    if args.archive.exists():
        raise ValueError("archive destination already exists")
    with tempfile.NamedTemporaryFile(dir=args.archive.parent) as output:
        command("age", "-R", args.recipients, archive, stdout=output)
        output.flush()
        os.fsync(output.fileno())
        os.link(output.name, args.archive)
    return metadata


def verify(archive, identity, scratch):
    package_path = scratch / "archive.tar"
    command("age", "-d", "-i", identity, "-o", package_path, archive)
    with tarfile.open(package_path, "r") as package:
        members = package.getmembers()
        if sorted(member.name for member in members) != ["database.dump", "manifest.json"]:
            raise ValueError("unexpected archive members")
        for member in members:
            if not member.isfile() or (member.name == "manifest.json" and member.size > 16384):
                raise ValueError("invalid archive member")
            with (
                package.extractfile(member) as source,
                (scratch / member.name).open("wb") as target,
            ):
                shutil.copyfileobj(source, target)
    metadata = json.loads((scratch / "manifest.json").read_text(encoding="utf-8"))
    dump = scratch / "database.dump"
    if (
        metadata["version"] != 1
        or metadata["storage"] != "postgresql"
        or metadata["sha256"] != digest(dump)
    ):
        raise ValueError("manifest or database checksum invalid")
    command("pg_restore", "--list", dump, stdout=subprocess.DEVNULL)
    return metadata


def restore(args, scratch):
    metadata = verify(args.archive, args.identity, scratch)
    database = sql("SELECT current_database()")
    if args.confirm_database != database or os.environ.get("PGDATABASE") != database:
        raise ValueError("destination confirmation mismatch")
    if (
        sql("""
        SELECT count(*) FROM pg_namespace n LEFT JOIN pg_class c ON n.oid = c.relnamespace
        WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
          AND n.nspname NOT LIKE 'pg_%'
          AND (n.nspname <> 'public' OR c.oid IS NOT NULL)
    """)
        != "0"
    ):
        raise ValueError("restore destination must be empty")
    command(
        "pg_restore",
        "--dbname",
        database,
        "--exit-on-error",
        "--single-transaction",
        "--no-owner",
        scratch / "database.dump",
    )
    return metadata


def expire(args):
    if args.days < 1 or not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", args.approval):
        raise ValueError("positive approved retention and approval reference required")
    cutoff = datetime.now(UTC) - timedelta(days=args.days)
    removed = []
    audit_log = args.audit.open("a", encoding="utf-8") if args.apply else nullcontext()
    with audit_log as audit:
        for archive in sorted(args.directory.glob("schedora-*.age")):
            if not archive.is_file() or archive.is_symlink():
                continue
            with tempfile.TemporaryDirectory() as temporary:
                metadata = verify(archive, args.identity, Path(temporary))
            if datetime.fromisoformat(metadata["captured_at"]) >= cutoff:
                continue
            event = {
                "archive": archive.name,
                "approval": args.approval,
                "at": datetime.now(UTC).isoformat(),
            }
            if audit is not None:
                for state in ("started", "removed"):
                    if state == "removed":
                        archive.unlink()
                    audit.write(json.dumps({**event, "state": state}) + "\n")
                    audit.flush()
                    os.fsync(audit.fileno())
            removed.append(archive.name)
    return {"eligible": removed, "applied": args.apply}


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics-dir", type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("backup", "verify", "restore"):
        sub = actions.add_parser(action)
        sub.add_argument("archive", type=Path)
        if action == "backup":
            sub.add_argument("--recipients", required=True, type=Path)
            sub.add_argument("--release", required=True)
            sub.add_argument("--profile", required=True, choices=["saas", "on_premise"])
        else:
            sub.add_argument("--identity", required=True, type=Path)
        if action == "restore":
            sub.add_argument("--confirm-database", required=True)
    sub = actions.add_parser("expire")
    sub.add_argument("directory", type=Path)
    sub.add_argument("--identity", required=True, type=Path)
    sub.add_argument("--days", required=True, type=int)
    sub.add_argument("--approval", required=True)
    sub.add_argument("--audit", required=True, type=Path)
    sub.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    started = time.monotonic()
    success = False
    try:
        if args.action in {"backup", "restore"} and (
            os.environ.get("PGSSLMODE") != "verify-full"
            or not os.environ.get("PGSSLROOTCERT")
            or not os.environ.get("PGHOST")
        ):
            raise ValueError("verified PostgreSQL TLS with an explicit host and CA is required")
        with tempfile.TemporaryDirectory() as temporary:
            scratch = Path(temporary)
            result = {
                "backup": lambda: backup(args, scratch),
                "verify": lambda: verify(args.archive, args.identity, scratch),
                "restore": lambda: restore(args, scratch),
                "expire": lambda: expire(args),
            }[args.action]()
        success = True
        print(json.dumps({**result, "seconds": round(time.monotonic() - started, 3)}))
    finally:
        if args.metrics_dir:
            # Unique temporary name and atomic replacement for concurrent scrapes.
            with tempfile.NamedTemporaryFile(
                dir=args.metrics_dir, delete=False, mode="w"
            ) as metric:
                label = f'{{operation="{args.action}"}}'
                metric.write(
                    f"schedora_recovery_last_success{label} {int(success)}\n"
                    f"schedora_recovery_last_run_timestamp_seconds{label} {time.time()}\n"
                    f"schedora_recovery_last_duration_seconds{label} {time.monotonic() - started}\n"
                )
                os.fchmod(metric.fileno(), 0o644)
            os.replace(metric.name, args.metrics_dir / f"{args.action}.prom")


if __name__ == "__main__":
    main()
