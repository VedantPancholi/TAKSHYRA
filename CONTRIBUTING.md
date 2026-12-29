# Contributing to TAKSHYRA

Read the [engineering record](docs/IMPLEMENTATION_STATUS.md) and [license decision](LICENSE_DECISION.md) before assuming production support or reuse rights.

## Start with a reproducible problem

Include the expected outcome, actual outcome, commit, operating system, and minimal synthetic inputs. Remove credentials, customer records, raw cloud logs and private endpoints. Label real provider observations separately from simulated or caller-reported outcomes.

Good first contributions:

- A job using the [external reporting contract](docs/49_EXTERNAL_PIPELINES.md), with documented execution and quality failures.
- A regression test for a demonstrated tenant, retry, pagination or approval defect.
- An accessibility or workflow improvement in an existing console module.
- A corrected runbook tested from a fresh checkout.

## Focused branches and verification

Use `feat/<capability>`, `fix/<problem>`, `test/<scenario>` or `docs/<topic>`. Preserve unrelated local edits. Keep commits short and meaningful, such as `feat: report external pipeline outcomes`.

```text
uv sync --locked --extra test
uv run --locked ruff check takshyra tests migrations scripts examples/external_csv
uv run --locked python -m pytest -q
uv run --locked python scripts/validate_blueprint.py
docker compose up --build -d --wait
docker compose exec -T api python scripts/smoke_external.py
```

Run affected existing Compose smokes too. The complete sequence is in [.github/workflows/local-core.yml](.github/workflows/local-core.yml). PostgreSQL concurrency checks are required for delivery/idempotency changes; SQLite tests alone do not establish concurrency correctness. UI changes need TypeScript/build checks and browser checks at desktop and narrow widths.

## Integration invariants

- Bind tenant and role to the authenticated principal on the server.
- Accept bounded typed metadata. Do not accept arbitrary shell, SQL, Python, Terraform or cloud commands as actions.
- Keep execution, quality and verification distinct. Reported success is not verified recovery.
- Make delivery retries idempotent and conflicting terminal reports explicit.
- Commit observations, incidents and domain audit together.
- Describe supported actions' targets, preconditions, authorization, effects and verification.
- Keep model outputs advisory and grounded in available evidence.

## Pull requests

Explain the user problem, implemented scope, migration impact, tenant/authorization behavior, exact commands and observed results, limitations, and changed docs. Include screenshots when they explain an interaction or state. Do not commit `.env`, credentials, private prompts, generated databases or customer data.

Specs can describe future work. Update the engineering record only with behavior actually implemented and checked. A passing mock-provider test does not establish a live cloud integration.
