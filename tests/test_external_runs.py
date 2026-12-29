# ruff: noqa: F811
import json
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from test_foundation import auth, local as local
from takshyra.api import app
from takshyra.auth import Identity
from takshyra import external_runs
from takshyra.external_runs import RunReport, ingest
from takshyra.models import AuditEvent, ExternalRunObservation, Incident, IncidentEvent, Pipeline, User, now


def report(**overrides):
    return {
        "external_run_id": "scheduled-job:attempt-1", "execution_status": "SUCCEEDED",
        "quality_status": "FAIL", "started_at": "2026-01-02T10:00:00Z",
        "finished_at": "2026-01-02T10:01:00Z", "rows_written": 2, **overrides,
    }


def client_for(user="demo-a-executor", tenant="demo-a"):
    headers, credentials = auth(user, tenant)
    client = TestClient(app, headers=headers)
    client.auth = credentials
    return client


def register(client, name="external-orders"):
    result = client.post("/api/v1/pipelines", json={"name": name})
    assert result.status_code == 201, result.text
    return result.json()["id"]


@pytest.mark.parametrize("override", [
    {"rows_written": True}, {"rows_written": "2"}, {"rows_written": 2.0},
    {"rows_written": -1}, {"rows_written": 2147483648},
    {"external_run_id": " "}, {"external_run_id": "x" * 129},
    {"external_run_id": "<script>"}, {"external_run_id": "job\nspoof"},
    {"execution_status": "RUNNING"}, {"quality_status": "PENDING"},
    {"execution_status": "FAILED", "quality_status": "PASS"},
    {"execution_status": "CANCELLED", "quality_status": "FAIL"},
    {"started_at": "2026-01-02T10:00:00"}, {"started_at": 1767348000},
    {"started_at": "1767348000"},
    {"started_at": "0001-01-01T00:00:00+01:00"},
    {"finished_at": "9999-12-31T23:59:59-01:00"},
    {"finished_at": "2026-01-01T10:00:00Z"},
    {"finished_at": (now() + timedelta(days=1)).isoformat()},
    {"tenant_id": "other"}, {"provenance": "verified"}, {"logs": "not accepted"},
])
def test_strict_contract(override):
    with pytest.raises(ValidationError):
        RunReport.model_validate(report(**override))


def test_reporting_replay_history_and_no_automatic_recovery(local):
    _, engine = local
    client = client_for()
    pid = register(client)
    assert client.post("/api/v1/pipelines", json={"name": "external-orders"}).json() == {
        "id": pid, "name": "external-orders", "source_kind": "external_v1", "created": False,
    }
    route = f"/api/v1/pipelines/{pid}/observations"
    first = client.post(route, json=report())
    assert first.status_code == 201
    result = first.json()
    assert result["incident_id"] and result["provenance"] == "reported"
    assert result["started_at"].endswith("+00:00")
    # Equivalent offsets and omitted optional nulls have one canonical identity.
    duplicate = client.post(route, json=report(started_at="2026-01-02T15:30:00+05:30"))
    assert duplicate.status_code == 200 and duplicate.json()["id"] == result["id"]
    assert duplicate.json()["created"] is False
    assert client.post(route, json=report(quality_status="PASS")).status_code == 409
    for index, execution, quality in [(2, "SUCCEEDED", "PASS"), (3, "CANCELLED", "UNKNOWN"),
                                      (4, "FAILED", "UNKNOWN")]:
        response = client.post(route, json=report(external_run_id=f"attempt-{index}",
                                                 execution_status=execution, quality_status=quality))
        assert response.status_code == 201
        assert bool(response.json()["incident_id"]) == (execution == "FAILED")
    with Session(engine) as db:
        assert db.get(Incident, result["incident_id"]).status == "OPEN"
        assert db.get(Incident, result["incident_id"]).occurrence_count == 1
        assert db.scalar(select(func.count()).select_from(IncidentEvent).where(
            IncidentEvent.incident_id == result["incident_id"])) == 1
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.action == "EXTERNAL_RUN_REPORT")) == 4
        # Tie-breaking must work even at identical receipt timestamps.
        for row in db.scalars(select(ExternalRunObservation)):
            row.received_at = now().replace(microsecond=0)
        db.commit()
    seen = []
    cursor = None
    for _ in range(4):
        page = client.get(route, params={"limit": 1, **({"before": cursor} if cursor else {})}).json()
        seen.extend(row["id"] for row in page["items"])
        cursor = page["next_cursor"]
    assert len(set(seen)) == 4 and cursor is None
    assert client.get(route, params={"limit": 101}).status_code == 422
    assert client.get(route, params={"before": str(uuid4())}).status_code == 404
    null_report = report(external_run_id="null-rows", rows_written=None)
    assert client.post(route, json=null_report).status_code == 201
    null_report.pop("rows_written")
    assert client.post(route, json=null_report).status_code == 200


def test_reporting_boundaries_and_execution_isolation(local):
    _, engine = local
    client = client_for()
    pid = register(client)
    other_pid = register(client, "other-external")
    route = f"/api/v1/pipelines/{pid}/observations"
    recorded = client.post(route, json=report()).json()
    viewer = client_for("demo-a-viewer")
    foreign = client_for("demo-b-executor", "demo-b")
    assert viewer.get(route).status_code == 200
    assert viewer.post(route, json=report()).status_code == 403
    assert viewer.post("/api/v1/pipelines", json={"name": "denied"}).status_code == 403
    for path in [f"/api/v1/pipelines/{pid}", route]:
        assert foreign.get(path).status_code == 404
        assert TestClient(app).get(path).status_code == 401
    assert foreign.post(route, json=report()).status_code == 404
    assert foreign.get(f"/api/v1/incidents/{recorded['incident_id']}").status_code == 404
    assert client.get(f"/api/v1/pipelines/{other_pid}/observations",
                      params={"before": recorded["id"]}).status_code == 404
    assert client.post(f"/api/v1/pipelines/{pid}/runs", json={}).status_code == 422
    assert client.post(f"/api/v1/incidents/{recorded['incident_id']}/shadow-replays").status_code == 409
    local_pipeline = next(row for row in client.get("/api/v1/pipelines").json()["items"]
                          if row["source_kind"] == "seed_orders_v1")
    assert client.post(f"/api/v1/pipelines/{local_pipeline['id']}/observations",
                       json=report()).status_code == 422
    assert client.post("/api/v1/pipelines", json={"name": local_pipeline["name"]}).status_code == 409
    # Names are scoped to the authenticated tenant.
    assert register(foreign) != pid
    invalid = [b'{"name":"first","name":"second"}', b'{"name":',
               b'{"name":"ok","password":"DO_NOT_ECHO"}', b'\xff', b'[' * 4000]
    for payload in invalid:
        response = client.post("/api/v1/pipelines", content=payload,
                               headers={"Content-Type": "application/json"})
        assert response.status_code == 422 and "DO_NOT_ECHO" not in response.text
    # Actual bytes matter, including chunked multi-byte bodies and false lengths.
    response = client.post(route, content=iter([b'{"logs":"', ("\u00e9" * 5000).encode(), b'"}']),
                           headers={"Content-Type": "application/json", "Content-Length": "10"})
    assert response.status_code == 413
    assert client.post(route, content="{}", headers={"Content-Type": "text/plain"}).status_code == 415
    assert client.post(route, json=report(), headers={"Content-Encoding": "gzip"}).status_code == 415
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(ExternalRunObservation)) == 1


def test_transaction_rollback_after_insert(local, monkeypatch):
    _, engine = local
    client = client_for()
    pid = register(client)
    with Session(engine) as db:
        pipeline = db.get(Pipeline, pid)
        user = db.scalar(select(User).where(User.username == "demo-a-executor"))
        principal = Identity(user.id, user.username, pipeline.tenant_id, "demo-a", "executor")
    original = external_runs.record_observation

    def fail_after_incident(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("injected failure before commit")

    monkeypatch.setattr(external_runs, "record_observation", fail_after_incident)
    with Session(engine) as db:
        with pytest.raises(RuntimeError):
            ingest(db, principal, pid, RunReport.model_validate(report()))
        db.rollback()
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(ExternalRunObservation)) == 0
        assert db.scalar(select(func.count()).select_from(Incident)) == 0
        assert db.scalar(select(func.count()).select_from(IncidentEvent)) == 0
    monkeypatch.setattr(external_runs, "record_observation", original)
    assert client.post(f"/api/v1/pipelines/{pid}/observations", json=report()).status_code == 201


def test_report_error_does_not_echo_input(local):
    client = client_for()
    pid = register(client)
    invalid = report(logs="DO_NOT_ECHO")
    response = client.post(f"/api/v1/pipelines/{pid}/observations", json=invalid)
    assert response.status_code == 422
    assert "DO_NOT_ECHO" not in response.text
    schema = client.get("/openapi.json").json()
    body = schema["paths"]["/api/v1/pipelines/{pipeline_id}/observations"]["post"]["requestBody"]
    assert "external_run_id" in json.dumps(body)
