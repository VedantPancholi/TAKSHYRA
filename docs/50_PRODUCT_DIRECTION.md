# Product direction and next release gates

## End goal

An engineer connects an existing pipeline, sees a failed or suspicious outcome, follows evidence to affected assets, reviews an allowed response, and establishes whether it restored the required data properties. Execution and correctness decisions remain deterministic and auditable. Optional AI explains evidence and proposes checks.

The initial audience is an engineer maintaining Python batch jobs who needs a reproducible failure-to-investigation workflow. Multi-cloud operations and new-pipeline generation should grow from demonstrated use.

## Delivered increment

[External reporting](49_EXTERNAL_PIPELINES.md) connects an ordinary CSV job to the console, separates execution and quality, records incidents, handles replay/conflicts, and gives contributors a provider-neutral contract. The job can run outside TAKSHYRA's worker. This increment does not complete M10 or establish production readiness.

## Ordered gates

| Priority | Deliverable | Completion evidence |
|---|---|---|
| 1 | Independent onboarding and useful pilot | Another engineer runs a clean checkout, connects a job they own, reproduces failure and explains evidence without author assistance; record friction and fixes |
| 2 | Production identity | Separate service and interactive identities, rotation/revocation, tenant-scoped least privilege, TLS deployment and negative authorization tests |
| 3 | One authorized live provider | Scoped sandbox credentials, real run IDs matched to provider console, failure/delay/permission-loss/replay evidence, costs and cleanup; start read-only |
| 4 | Operational hardening | Measured load limits, quotas/backpressure, retention, backup/restore rehearsal, delivery outage/recovery and actionable health signals |
| 5 | Governed external response | One narrow action with preconditions, separate approval, idempotency, rollback/compensation where applicable and independent data checks |
| 6 | New-pipeline planning | Structured sources, destinations, cadence, quality, ownership and constraints; reviewable plan and tested repository artifact; explicitly governed deployment |
| 7 | Reusable public release | Owner-selected license, install/run guide, supported-version matrix, changelog, reproducible demo and evidence-backed release notes |

The owner can resolve licensing before these engineering gates. Do not describe the project as licensed open source until then.

## Provider strategy

The terminal-report contract gives different environments a shared outcome language. Adapters still need provider-specific authentication, target mapping, permissions, failure handling and verification. Generic reporting does not grant the ability to repair a cloud job. Validate one live adapter before widening coverage.

## Measure useful progress

- Actual steps and time for an independent contributor's first job report.
- Failures with enough evidence to identify a useful next check.
- Conflicting reports, delayed delivery and unresolved `UNKNOWN` cases.
- Time to independently verified recovery only where verification exists.
- Load-test conditions and limits before publishing throughput numbers.

GitHub adoption and commercial value must be earned. Runnable examples, reproducible failure handling and clear contribution boundaries make the project's usefulness testable.
