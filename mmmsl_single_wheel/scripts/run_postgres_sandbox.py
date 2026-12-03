#!/usr/bin/env python3
"""Disposable PostgreSQL 15 validation. Never reads .env or a database URL."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURE = ROOT / "fixtures" / "import_simulated.sql"
UPSTREAM_COMMIT = "be68ae3a714ed1bbca8197b91f115e6f9303c1fe"


def execute_sandbox(fixture: Path) -> int:
    output_dir = ROOT / "results"
    output_dir.mkdir(exist_ok=True)
    report = {
        "status": "NOT_RUN",
        "scope": "SIMULATED SOFTWARE TEST ONLY",
        "image": "postgres:15-alpine",
        "database": "mmmsl_test",
        "upstream_commit": UPSTREAM_COMMIT,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "steps": [],
        "postgres_executed": False,
    }
    logs: list[str] = []
    compose_command: list[str] | None = None
    container_started = False
    docker = shutil.which("docker")
    temp_dir = tempfile.TemporaryDirectory(prefix="mmmsl-pg-sandbox-")

    # Never pass ambient PostgreSQL/Compose/production database settings to subprocesses.
    clean_env = {
        k: v for k, v in os.environ.items()
        if not k.startswith(("PG", "POSTGRES_", "COMPOSE_")) and k != "DATABASE_URL"
    }

    def run(command: list[str], stdin: str | None = None, timeout: int = 120,
            expected_error: str | None = None) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            command, input=stdin, text=True, encoding="utf-8", errors="replace",
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=clean_env,
            timeout=timeout, check=False,
        )
        logs.append("$ " + " ".join(command))
        if result.stdout:
            logs.append(result.stdout)
        if result.stderr:
            logs.append(result.stderr)
        if expected_error is not None:
            if result.returncode == 0 or expected_error not in result.stderr + result.stdout:
                raise RuntimeError("Expected refusal was not verified: " + expected_error)
        elif result.returncode != 0:
            raise RuntimeError("Command failed: " + " ".join(command) + "\n" + result.stderr[-4000:])
        return result

    def step(label: str) -> None:
        report["steps"].append(label)
        print(label, flush=True)

    def sql(contents: str, expected_error: str | None = None) -> str:
        if compose_command is None:
            raise RuntimeError("Sandbox container was not created")
        command = compose_command + [
            "exec", "-T", "db", "env", "PGOPTIONS=-c mmmsl.sandbox=on",
            "psql", "-X", "-v", "ON_ERROR_STOP=1",
            "--host", "/var/run/postgresql", "--username", "mmmsl_test",
            "--dbname", "mmmsl_test", "--file", "-",
        ]
        result = run(command, stdin=contents, expected_error=expected_error)
        return result.stdout

    try:
        if docker is None:
            report["reason"] = "Docker executable unavailable. PostgreSQL migration and regression were not executed."
            print("NOT_RUN: " + report["reason"], flush=True)
            return 2
        if os.environ.get("DOCKER_HOST"):
            report["reason"] = "DOCKER_HOST is set. Use a local Docker context with DOCKER_HOST unset."
            print("NOT_RUN: " + report["reason"], flush=True)
            return 2
        if not fixture.is_file():
            report["reason"] = "Shared fixture SQL is missing; generate fixtures/import_simulated.sql with the offline exporter first."
            print("NOT_RUN: " + report["reason"], flush=True)
            return 2

        fixture_sql = fixture.read_text(encoding="utf-8-sig")
        if re.search(r"(?m)^\s*\\", fixture_sql) or re.search(
            r"\b(dblink|postgres_fdw|CREATE\s+SERVER|COPY\s+.+?PROGRAM)\b",
            fixture_sql, flags=re.IGNORECASE | re.DOTALL
        ):
            raise RuntimeError("Fixture contains connection/metacommand/external-execution constructs; refused.")

        # Context inspection reads local Docker configuration before contacting its daemon.
        context = run([docker, "context", "show"]).stdout.strip()
        if not context:
            raise RuntimeError("Cannot resolve a local Docker context")
        context_info = json.loads(run([docker, "context", "inspect", context]).stdout)
        endpoint = context_info[0]["Endpoints"]["docker"]["Host"]
        if not (endpoint.startswith("unix:///") or endpoint.startswith("npipe:////./pipe/")):
            report["reason"] = "Selected Docker context is not a local Unix socket or local Windows named pipe."
            print("NOT_RUN: " + report["reason"], flush=True)
            return 2
        clean_env.pop("DOCKER_CONTEXT", None)
        project_name = "mmmsl-sim-" + uuid.uuid4().hex[:16]
        empty_env = Path(temp_dir.name) / "empty.env"
        empty_env.write_text("", encoding="utf-8")
        compose_command = [
            docker, "--context", context, "compose",
            "--project-name", project_name,
            "--project-directory", temp_dir.name,
            "--env-file", str(empty_env),
            "--file", str(ROOT / "compose.sandbox.yml"),
        ]
        resolved = json.loads(run(compose_command + ["config", "--format", "json"]).stdout)
        if set(resolved.get("services", {})) != {"db"}:
            raise RuntimeError("Only the disposable db service is permitted")
        service = resolved["services"]["db"]
        if service.get("image") != "postgres:15-alpine" or service.get("ports") or service.get("volumes"):
            raise RuntimeError("Sandbox must use PostgreSQL 15 with no ports or volumes")
        if not any("/var/lib/postgresql/data" in str(v) for v in service.get("tmpfs", [])):
            raise RuntimeError("PostgreSQL data must be on tmpfs")
        if not resolved.get("networks", {}).get("sandbox", {}).get("internal"):
            raise RuntimeError("Sandbox network must be internal")
        expected_environment = {
            "POSTGRES_DB": "mmmsl_test", "POSTGRES_USER": "mmmsl_test",
            "POSTGRES_PASSWORD": "mmmsl-synthetic-sandbox-only",
            "POSTGRES_INITDB_ARGS": "--encoding=UTF8 --locale=C",
            "PGDATA": "/var/lib/postgresql/data/pgdata",
        }
        if service.get("environment") != expected_environment:
            raise RuntimeError("Unexpected sandbox database environment")
        if service.get("command") != ["postgres", "-c", "listen_addresses=", "-c", "max_connections=20"]:
            raise RuntimeError("PostgreSQL TCP listening must remain disabled")
        step("Validated local Docker context and isolated Compose configuration")

        # Unique project name prevents reuse of any existing application container/database.
        container_started = True
        run(compose_command + ["up", "--detach", "--no-build"], timeout=300)
        for attempt in range(60):
            readiness = subprocess.run(
                compose_command + ["exec", "-T", "db", "pg_isready", "-h", "/var/run/postgresql",
                                   "-U", "mmmsl_test", "-d", "mmmsl_test"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=clean_env, check=False,
                timeout=10,
            )
            if readiness.returncode == 0:
                break
            time.sleep(1)
        else:
            raise RuntimeError("Fresh sandbox database did not become ready")
        report["postgres_executed"] = True
        report["server_version_output"] = sql("SHOW server_version;")
        step("Started fresh PostgreSQL 15 sandbox with Unix-socket access only")

        up = (ROOT / "database/migrations/003_mmmsl_single_wheel.up.sql").read_text(encoding="utf-8")
        down = (ROOT / "database/migrations/003_mmmsl_single_wheel.down.sql").read_text(encoding="utf-8")
        sql((ROOT / "database/tests/000_bootstrap_legacy.sql").read_text(encoding="utf-8"))
        sql(up)
        step("Applied additive migration over the synthetic legacy contract")
        sql(down)
        sql("DO $$ BEGIN IF to_regnamespace('mmmsl') IS NOT NULL THEN RAISE EXCEPTION 'Empty rollback failed'; END IF; END $$;")
        step("Verified empty-schema rollback")

        sql(up)
        sql(up, expected_error="MMMSL_ALREADY_INSTALLED")
        step("Verified repeated migration is refused atomically")
        sql("SET mmmsl.sandbox='off';\n" + up, expected_error="MMMSL_SANDBOX_REQUIRED")
        step("Verified missing sandbox opt-in is refused")

        sql(fixture_sql)
        step("Loaded the shared SIMULATED fixture generated by the offline importer")
        sql(fixture_sql)
        sql("DO $$ BEGIN IF (SELECT count(*) FROM mmmsl.measurements) <> 192 THEN RAISE EXCEPTION 'Fixture replay duplicated measurements'; END IF; END $$;")
        step("Verified identical fixture replay is idempotent and retains 192 observations")
        sql((ROOT / "database/tests/010_regression.sql").read_text(encoding="utf-8"))
        step("Completed PostgreSQL constraints, history, rate and precision regression")
        sql(down, expected_error="MMMSL_NONEMPTY_ROLLBACK_REFUSED")
        sql("""DO $$ BEGIN
          IF (SELECT count(*) FROM mmmsl.measurements) <> 192 THEN
            RAISE EXCEPTION 'Nonempty rollback damaged measurements';
          END IF;
          IF (SELECT wear_value FROM public.wear_records) <> 35.1234 THEN
            RAISE EXCEPTION 'Legacy data changed';
          END IF;
        END $$;""")
        step("Verified rollback refuses business data and preserves the fixture and legacy rows")
        report["status"] = "PASS"
        report["engineering_conclusion"] = "None. Synthetic software regression only."
    except (Exception, KeyboardInterrupt) as exc:
        report["status"] = "FAILED" if report["postgres_executed"] else "NOT_RUN"
        report["reason"] = str(exc)
        print(report["status"] + ": " + str(exc), file=sys.stderr, flush=True)
        return 1
    finally:
        if container_started and compose_command is not None:
            try:
                run(compose_command + ["down", "--volumes"], timeout=120)
                report["cleanup"] = "Disposable container/network removed; tmpfs data discarded."
            except Exception as cleanup_error:
                report["cleanup"] = "Cleanup failed: " + str(cleanup_error)
                report["status"] = "FAILED"
                print(report["cleanup"], file=sys.stderr, flush=True)
        temp_dir.cleanup()
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        (output_dir / "postgres_execution.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        (output_dir / "postgres_execution.log").write_text("\n".join(logs), encoding="utf-8")
    if report["status"] == "PASS":
        print("PASS: PostgreSQL sandbox checks and cleanup completed. This is not an engineering approval.", flush=True)
        return 0
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE,
                        help="Reviewed shared synthetic INSERT script; default fixtures/import_simulated.sql")
    args = parser.parse_args()
    return execute_sandbox(args.fixture.resolve())


if __name__ == "__main__":
    sys.exit(main())

