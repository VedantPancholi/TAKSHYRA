"""Real CSV execution/report delivery and PostgreSQL concurrency acceptance gate."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from takshyra.auth import Identity
from takshyra.client import ReportingClient
from takshyra.db import engine
from takshyra.external_runs import PipelineRegistration, RunReport, ingest, register
from takshyra.models import AuditEvent, ExternalRunObservation, Incident, IncidentEvent, Tenant, User


def main():
    database = engine()
    assert database.dialect.name == "postgresql", "Concurrency gate requires PostgreSQL"
    password = os.environ["DEMO_A_EXECUTOR_PASSWORD"]
    client = ReportingClient("http://127.0.0.1:8000", tenant="demo-a",
                             username="demo-a-executor", password=password)
    name = "external_csv_smoke"
    pid = client.register(name)["id"]
    env = {**os.environ, "TAKSHYRA_URL": "http://127.0.0.1:8000", "TAKSHYRA_TENANT": "demo-a",
           "TAKSHYRA_USERNAME": "demo-a-executor", "TAKSHYRA_PASSWORD": password}
    with TemporaryDirectory(prefix="takshyra-external-") as folder:
        root = Path(folder)
        for source, exit_code, execution, quality in [
            ("orders.csv", 0, "SUCCEEDED", "PASS"),
            ("invalid_orders.csv", 1, "SUCCEEDED", "FAIL"),
            ("missing.csv", 1, "FAILED", "UNKNOWN"),
        ]:
            result = subprocess.run([sys.executable, "examples/external_csv/run.py", "--name", name,
                                     "--input", f"examples/external_csv/{source}",
                                     "--output", str(root / source)], env=env,
                                    capture_output=True, text=True, timeout=60)
            assert result.returncode == exit_code, result.stdout + result.stderr
            report_file = next((root / source).glob("*/report.json"))
            report = json.loads(report_file.read_text())
            assert report["execution_status"] == execution and report["quality_status"] == quality
            with Session(database) as db:
                row = db.scalar(select(ExternalRunObservation).where(
                    ExternalRunObservation.pipeline_id == pid,
                    ExternalRunObservation.external_run_id == report["external_run_id"],
                ))
                assert row and bool(row.incident_id) == (exit_code == 1)
            if quality == "PASS":
                output = (report_file.parent / "customer_totals.csv").read_text()
                assert "acme,150.00" in output and "birch,80.00" in output
            replay = subprocess.run([sys.executable, "examples/external_csv/run.py", "--name", name,
                                     "--replay", str(report_file)], env=env,
                                    capture_output=True, text=True, timeout=60)
            assert replay.returncode == exit_code and "created: False" in replay.stdout
        # A refused connection preserves the finished job and its exact report.
        offline = {**env, "TAKSHYRA_URL": "http://127.0.0.1:1"}
        result = subprocess.run([sys.executable, "examples/external_csv/run.py", "--name", name,
                                 "--output", str(root / "offline")], env=offline,
                                capture_output=True, text=True, timeout=30)
        assert result.returncode == 2
        saved = next((root / "offline").glob("*/report.json"))
        assert json.loads(saved.read_text())["execution_status"] == "SUCCEEDED"
        result = subprocess.run([sys.executable, "examples/external_csv/run.py", "--name", name,
                                 "--replay", str(saved)], env=env,
                                capture_output=True, text=True, timeout=30)
        assert result.returncode == 0

    with Session(database) as db:
        tenant = db.scalar(select(Tenant).where(Tenant.slug == "demo-a"))
        user = db.scalar(select(User).where(User.username == "demo-a-executor"))
        principal = Identity(user.id, user.username, tenant.id, tenant.slug, "executor")
    # Concurrent registration is also idempotent at the database boundary.
    registration = PipelineRegistration(name=f"race-{uuid4()}")
    barrier = Barrier(6)

    def register_once(_):
        with Session(database) as db:
            barrier.wait(timeout=15)
            row, created = register(db, principal, registration)
            db.commit()
            return row.id, created

    with ThreadPoolExecutor(max_workers=6) as pool:
        registered = list(pool.map(register_once, range(6)))
    assert len({row[0] for row in registered}) == 1
    assert sum(row[1] for row in registered) == 1
    race_pid = registered[0][0]
    report = RunReport(external_run_id=str(uuid4()), execution_status="FAILED", quality_status="UNKNOWN",
                       started_at="2026-01-01T10:00:00Z", finished_at="2026-01-01T10:01:00Z")
    barrier = Barrier(20)

    def ingest_once(payload):
        with Session(database) as db:
            barrier.wait(timeout=15)
            try:
                row, created = ingest(db, principal, race_pid, payload)
                db.commit()
                return row.id, created
            except HTTPException as exc:
                db.rollback()
                return None, exc.status_code

    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(ingest_once, [report] * 20))
    assert len({row[0] for row in results}) == 1 and sum(row[1] for row in results) == 1
    observation_id = results[0][0]
    with Session(database) as db:
        row = db.get(ExternalRunObservation, observation_id)
        assert db.get(Incident, row.incident_id).occurrence_count == 1
        assert db.scalar(select(func.count()).select_from(IncidentEvent).where(
            IncidentEvent.source_id == observation_id)) == 1
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.target_id == observation_id)) == 1
    barrier = Barrier(2)
    run_id = str(uuid4())
    conflicting = [report.model_copy(update={"external_run_id": run_id, "rows_written": rows})
                   for rows in [1, 2]]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(ingest_once, conflicting))
    assert sorted(row[1] for row in results) == [True, 409]
    print("External integration passed: CSV success, quality failure, execution failure, offline replay,")
    print("6 concurrent registrations, 20 identical reports, and conflicting concurrent reports.")


if __name__ == "__main__":
    main()
