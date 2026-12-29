# External pipeline reporting

## Purpose and boundary

Run your existing job in its existing environment, then send TAKSHYRA terminal outcome metadata. A Python script, scheduler task or cloud job can report if it can reach the API. This provider-neutral contract does not establish an AWS/Azure connection or grant permission to operate cloud resources.

The server currently accepts development Basic authentication only in `APP_ENV=development`. Compose binds ports to loopback. Production identity, workload credentials and exposed deployments remain release gates.

## Walkthrough

Start the stack using the [README](../README.md). This command works in PowerShell and a POSIX shell. It reads the existing password inside the container without printing it:

```text
docker compose exec -T api python -c "import os,subprocess,sys; os.environ['TAKSHYRA_PASSWORD']=os.environ['DEMO_A_EXECUTOR_PASSWORD']; sys.exit(subprocess.call([sys.executable,'examples/external_csv/run.py','--output','/app/data/output/external-csv']))"
```

The job reads three input rows, aggregates two customer totals, writes `customer_totals.csv` and metadata-only `report.json` under a unique run folder, registers `customer_totals`, then reports. Output totals are `acme=150.00` and `birch=80.00`. CSV contents are not uploaded. `/app/data/output` is the existing persistent local artifact volume.

Sign in as `demo-a-executor`, open **Pipelines → customer_totals**, and refresh history. Execution is `SUCCEEDED`, quality is `PASS`, rows written is `2`.

### Quality failure

```text
docker compose exec -T api python -c "import os,subprocess,sys; os.environ['TAKSHYRA_PASSWORD']=os.environ['DEMO_A_EXECUTOR_PASSWORD']; sys.exit(subprocess.call([sys.executable,'examples/external_csv/run.py','--input','examples/external_csv/invalid_orders.csv','--output','/app/data/output/external-csv']))"
```

The negative amount fails the example's quality check after aggregation completes. An `EXTERNAL_QUALITY_FAILED` incident opens. Exit code `1` is expected. The sample writes scratch output even on quality failure; it is not a publication gate.

### Execution failure

```text
docker compose exec -T api python -c "import os,subprocess,sys; os.environ['TAKSHYRA_PASSWORD']=os.environ['DEMO_A_EXECUTOR_PASSWORD']; sys.exit(subprocess.call([sys.executable,'examples/external_csv/run.py','--input','examples/external_csv/missing.csv','--output','/app/data/output/external-csv']))"
```

The missing input produces `FAILED / UNKNOWN` and an execution incident. Exit code `1` is expected.

### Delivery failure and replay

If delivery fails, the job exits `2` after saving its report. Replace `REPORT_PATH` below with the printed `report.json` path. Keep the same pipeline name if you used a custom `--name`:

```text
docker compose exec -T api python -c "import os,subprocess,sys; os.environ['TAKSHYRA_PASSWORD']=os.environ['DEMO_A_EXECUTOR_PASSWORD']; sys.exit(subprocess.call([sys.executable,'examples/external_csv/run.py','--replay','REPORT_PATH']))"
```

This resends the exact report without rerunning the job. Duplicate delivery returns the same observation with `created: false`. Replay preserves the job's exit result (`0` or `1`). Store reports durably in a real scheduler; this client has no background delivery daemon.

For all cases plus PostgreSQL concurrency checks:

```text
docker compose exec -T api python scripts/smoke_external.py
```

The smoke creates local pipelines and incidents, using temporary CSV artifacts. The individual commands above preserve artifacts in the Compose volume.

## Connect your own Python job

`takshyra/client.py` imports only the standard library. Install this repository with `python -m pip install --no-deps .` when only the reporting client is needed. Server commands require normal project dependencies. There is no separately published SDK package yet.

Use Python 3.12 or 3.13 (the project's supported range). To run outside Docker, first install the project, set `TAKSHYRA_PASSWORD` in your terminal to your private executor password, and then run:

```text
python examples/external_csv/run.py --name host_customer_totals
```

The example defaults to `http://127.0.0.1:8000`, `demo-a`, and `demo-a-executor`. Override with `TAKSHYRA_URL`, `TAKSHYRA_TENANT` and `TAKSHYRA_USERNAME`. On the host, loopback reaches the published API. Inside a container, loopback refers to that container; the documented Compose example works because it runs in the API container. A separately networked container needs a reachable HTTPS endpoint; the client deliberately refuses plaintext HTTP to non-loopback hosts.

```python
import os
from takshyra.client import ReportingClient

client = ReportingClient(
    os.environ["TAKSHYRA_URL"],
    tenant=os.environ["TAKSHYRA_TENANT"],
    username=os.environ["TAKSHYRA_USERNAME"],
    password=os.environ["TAKSHYRA_PASSWORD"],
)
pipeline = client.register("daily_orders")
result = client.report(pipeline["id"], {
    "external_run_id": "scheduler-run-123:attempt-1",
    "execution_status": "SUCCEEDED",
    "quality_status": "PASS",
    "started_at": "2026-01-02T10:00:00Z",
    "finished_at": "2026-01-02T10:01:00Z",
    "rows_written": 250,
})
```

Replace illustrative values with measured results. Use `UNKNOWN` when no quality checks ran; process success alone does not establish quality. Persist the report before delivery. Use a new ID for each execution attempt and replay the same saved payload on transport failure.

The client accepts HTTPS origins or loopback HTTP, refuses redirects, caps payload size and defaults to a 10-second timeout. Credentials are not written to report files. `ReportingError.status` is the HTTP status, or `None` for transport/response failure. Investigate `409`; do not generate a new ID just to hide conflicting results.

## API contract

Base: `/api/v1`. Send Basic authentication and `X-Tenant-Slug`. Only executor/admin may register/report; tenant members may read. Tenant comes from authenticated identity. Request schemas are at local `/docs`.

| Method and path | Behavior |
|---|---|
| `POST /pipelines` | `{"name":"daily_orders"}` creates `external_v1`, `201`; same name returns `200`; collision with another source kind returns `409` |
| `GET /pipelines/{id}` | Tenant-scoped identity/source kind; foreign or missing ID returns `404` |
| `POST /pipelines/{id}/observations` | `201` created, `200` exact replay, `409` conflict; other source kinds rejected |
| `GET /pipelines/{id}/observations?limit=25&before=<observation-id>` | Newest receipt first with stable ID tie-breaker; `items` and nullable `next_cursor`; limit 1–100; cursor tenant/pipeline scoped |

Pipeline names are 1–64 ASCII letters/digits/dots/underscores/hyphens, starting with a letter/digit. The existing registry list returns at most 100 pipelines; detail/history remain accessible by ID.

| Report field | Constraint |
|---|---|
| `external_run_id` | 1–128 characters; starts with ASCII letter/digit; then letters/digits, `.`, `_`, `:`, `-`; identifies one terminal attempt |
| `execution_status` | `SUCCEEDED`, `FAILED`, `CANCELLED` |
| `quality_status` | `PASS`, `FAIL`, `UNKNOWN`; non-successful execution requires `UNKNOWN` |
| `started_at`, `finished_at` | ISO 8601 with timezone; finish >= start; finish at most five minutes ahead of server clock |
| `rows_written` | Optional integer/null, 0–2,147,483,647; booleans and numeric strings rejected |

Unknown fields, duplicate JSON keys, compressed bodies and malformed JSON are rejected. Streamed body cap: 8,192 bytes. No tenant, approval, provenance, paths, logs, code or data rows are accepted. Keep secrets and customer data out of identifiers.

Version-1 comparison normalizes timestamps to UTC and omitted `rows_written` to null. Uniqueness is `(tenant, pipeline, external_run_id)`. Reports are immutable; no update/delete API exists. Observation, incident effect and audit commit together. PostgreSQL uniqueness arbitrates competing deliveries.

History is ordered by **received** time; original start/finish times remain visible for delayed reports. Incident observation time is receipt time. Same-day matching failures use existing UTC-day incident grouping. Each distinct failing run adds one occurrence; replay adds none.

## Outcome semantics

| Execution | Quality | Incident effect |
|---|---|---|
| `FAILED` | `UNKNOWN` | `EXTERNAL_EXECUTION_FAILED` |
| `SUCCEEDED` | `FAIL` | `EXTERNAL_QUALITY_FAILED` |
| `SUCCEEDED` | `PASS` or `UNKNOWN` | None; does not resolve older incidents |
| `CANCELLED` | `UNKNOWN` | History only; no automatic incident |

Provenance is `reported`. Source data is not independently checked. External observations do not become executable internal runs and cannot use local fixture reprocessing. Incidents can be investigated and annotated; unsupported diagnosis remains uncertain. No publication status or verified-recovery claim is inferred.

## Verification and limits

Tests cover validation, role/tenant boundaries, source isolation, replay normalization, conflicts, rollback, cursor ties, byte caps, transport failure and redirect refusal. The smoke exercises actual CSV output, six simultaneous registrations, twenty identical reports and conflicting concurrent reports on PostgreSQL.

This is not a throughput benchmark. Production identity, quotas, retention, scheduler adapters, live cloud evidence, delivery buffering beyond a saved file, and external remediation remain open. Migration `0013_external_runs` adds a table/index; downgrade removes reported history.
