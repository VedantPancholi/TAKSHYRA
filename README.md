# TAKSHYRA

**A data reliability control plane for understanding pipeline failures and reviewing recovery actions.**

TAKSHYRA brings run outcomes, quality signals, incident evidence, lineage and governed actions into an operations console. It separates **“the job ran”**, **“the data passed its checks”**, and **“recovery was verified.”**

**Status: local developer preview.** You can report outcomes from an ordinary Python job today. Local repair demonstrations are bounded to the included fixture. Live Azure/AWS operation, production authentication and autonomous cloud repair have not been verified. See the [engineering record](docs/IMPLEMENTATION_STATUS.md).

## Try a real CSV job

Prerequisites: Docker with Compose, Git, and Python 3 for the one-time configuration helper. No cloud account, paid model or GPU is required.

From the repository root:

```text
python scripts/init_env.py
docker compose up --build -d --wait
docker compose exec -T api python scripts/smoke_external.py
```

The helper keeps an existing `.env` intact. On a fresh checkout it generates seven distinct local passwords. Do not commit that file.

The smoke command runs a CSV aggregation, a quality failure, a missing-input failure, and offline report replay. It also checks simultaneous submissions against PostgreSQL. It creates pipelines and incidents in the local `demo-a` tenant.

Expected output starts with `External integration passed`. If startup fails, run `docker compose logs --tail=50 api` and check the named configuration fields in your private `.env`.

Open **http://127.0.0.1:3000**, sign in as `demo-a-executor` using `DEMO_A_EXECUTOR_PASSWORD` from your local `.env`, and choose tenant `demo-a`.

1. Open **Pipelines → external_csv_smoke → View pipeline**.
2. Compare execution and quality for each run.
3. Select **View incident** on a failed result to inspect its evidence.
4. Follow the [external pipeline walkthrough](docs/49_EXTERNAL_PIPELINES.md) to run individual cases and connect your own script.

For approval and verified local recovery, see the [operator walkthrough](docs/42_M6_OPERATIONS_UI.md) and [shadow recovery guide](docs/44_M8_SHADOW_RECOVERY.md).

Use `docker compose stop` when finished. `docker compose start` resumes the services. Keep volumes to retain your local history.

## What works today

| Capability | Implemented scope |
|---|---|
| External reporting | Register a pipeline; report immutable terminal outcomes with a dependency-free Python client or HTTP; browse paginated history |
| Failure detection | Execution, quality and freshness incidents; tenant isolation; deduplicated deliveries and durable timelines |
| Local quality enforcement | Versioned contracts, deterministic checks, publication hold/quarantine for the included orders runner |
| Investigation | Explicit lineage and potential impact; evidence-linked hypotheses; optional Ollama with deterministic fallback |
| Governed actions | Server-side policy, separate requester/approver roles, exact-payload approval, bounded local effects and audit |
| Verified local recovery | Shadow replay and approved reprocessing of the fixed row-deficit scenario; independent outcome checks |
| Streaming | Local Redis Streams ingestion, checkpoints, duplicate handling and dead-letter cases |
| Azure groundwork | Bounded read-only ADF observer and persisted observations, tested with mocked provider responses |
| Console | Separate Overview, Incidents, Pipelines, Streaming and Actions routes; pipeline detail and run history |

External reports are labeled **reported**: they describe what the caller submitted. Later success does not automatically close a failure incident. TAKSHYRA does not execute arbitrary submitted code or modify the reporting job.

## Architecture and repository

```text
Your pipeline ── terminal metadata ──► FastAPI ──► PostgreSQL evidence
                                           │             │
                                           └────► incidents + audit
                                                         │
                                                 Next.js console

Local runner ──► contracts ──► policy / approval ──► verified local recovery
```

| Path | Responsibility |
|---|---|
| `takshyra/` | FastAPI services, reporting client, policy, workers and integrations |
| `apps/web/` | Next.js / TypeScript operations console |
| `migrations/` | Alembic migrations for PostgreSQL and migrated SQLite tests |
| `examples/external_csv/` | Executable job that keeps data local and reports outcome metadata |
| `tests/`, `scripts/smoke*.py` | Functional tests and Compose acceptance gates |
| `docs/` | Runbooks, engineering record and explicitly planned specifications |

## Development and contribution

```text
uv sync --locked --extra test
uv run --locked python -m pytest -q
uv run --locked ruff check takshyra tests migrations scripts examples/external_csv
uv run --locked python scripts/validate_blueprint.py
```

The Compose web build runs TypeScript checking and a production build. CI also runs local workflow smokes and PostgreSQL reporting race tests. The documentation validator checks links and structure only.

Start with [CONTRIBUTING.md](CONTRIBUTING.md), the [reporting contract](docs/49_EXTERNAL_PIPELINES.md), and [next release gates](docs/50_PRODUCT_DIRECTION.md). Useful contributions include reproducible integrations, failure regressions, accessible workflows, and deployment evidence.

## Remaining release gates

Production identity and service credentials, an authorized live-provider pilot, resource limits and operational recovery drills, and independent onboarding evidence remain open. Requirements-driven creation of new pipelines is a future reviewed planning workflow. A multi-agent system is not required for the current deterministic control plane.

## License

No open-source license has been granted yet. The owner must choose a license before others can rely on reuse or redistribution rights; see [LICENSE_DECISION.md](LICENSE_DECISION.md). Dependency and model licenses need separate review.
