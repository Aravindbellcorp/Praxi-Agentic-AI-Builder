# Stabilized modular monolith: ownership and release operations

This is the active stabilization architecture reference. Historical contributor handoffs, feature specifications and earlier release reports remain evidence of their recorded dates; they do not override the running release manifest or current shared contracts.

## Ownership and dependency direction

| Responsibility | Owning code |
| --- | --- |
| HTTP, sessions, tenant authentication, lifecycle composition | `workflow_api/main.py`, `security.py`, `service.py`, client isolation and route modules |
| Intent interpretation and validated proposals | `planner/`, application business planning and source/ontology binding modules |
| Capability registration, effect semantics and current authorization | `registry/`; `registry/operations.py` is the shared installed-operation effect map |
| Scheduling, DAG/delegation mechanics, frozen inputs, leases, state, receipts, retries | `runtime/` |
| Application callbacks injected into the runtime | `workflow_api/runtime_bindings.py`, installed by `WorkflowService` |
| Business action input/evidence/result semantics | `workflow_api/execution_actions.py`, `composition_execution.py`, tenant business handlers |
| CrewAI/model prompt formatting and application result schemas | `workflow_api/agent_models.py`, `subway_query_model.py` |
| Evidence-based aggregate reporting | `workflow_api/aggregate_math.py`, `subway_percentages.py` |
| Provider transports | Existing `runtime/connectors.py`, `connector_extension/`, application adapters; execution still passes through the shared executors |
| Approved business knowledge, relationships and source pins | `ontology/`, business ontology/knowledge/preparation modules |
| Persistence | `workflow_api/storage.py`, `postgres.py`, existing stores and migrations |
| Operational logs, correlation and measured trace export | `shared/operational_logging.py`, `execution_context.py`, `runtime/observability.py` |
| UI routes, draft presentation and persisted execution views | `frontend/` |

The four execution-core modules (`service`, `graph`, `delegation`, `executors`) no longer directly import API modules or HTTP frameworks. Application-owned callbacks are a fixed server-defined allowlist; workflows and model output cannot install callbacks. Registry discovery consumes shared execution-policy context without importing the runtime.

Six former runtime business/model modules retain small compatibility import facades for existing consumers. Public static graph input helpers retain the action facade for callers that use those public helpers without a runner instance. Their state/approval/source checks are unchanged. These compatibility paths are intentional remaining reverse edges, not a claim that every repository dependency has been eliminated. Planner authoring bindings and some legacy provider helpers also retain existing application dependencies; this phase avoids rewriting those working interfaces.

Ontology supplies approved meaning and source relationships. It does not grant tool permissions. Registry authorization and the runtime remain responsible for execution authority, budgets, ownership and effects.

## Specialized operations outside a workflow invocation

- Authenticated source/schema/provider discovery: metadata reads used to configure and validate plans; provider access remains scoped by the source/account owner.
- Health and adapter discovery: authenticated diagnostics, with no provider business action dispatch.
- Trigger polling: existing authenticated scheduler/checkpoint logic; resulting workflow actions still use runtime grants and approvals.
- Authorized case-evidence reads: case/source scope and evidence validation remain in the business investigation layer; runtime agent/tool work uses shared executors.
- Ontology publishing, extraction and configuration authoring: existing explicit management/job APIs, separate from runtime scheduling. They cannot create external-action authority merely by supplying knowledge or model text.

No new scheduler, broker, microservice or generic RAG replacement was introduced.

## Supported toolchains and dependency installation

Verified host: Python 3.12, Node 22.23.4, PostgreSQL 16 for disposable transaction tests. Production application stores remain SQLite. Versions are recorded in `.python-version` and `.nvmrc`.

```bash
python3.12 -m venv .local/phase4-venv
.local/phase4-venv/bin/python -m pip install -c requirements.lock.txt -r requirements-runtime.txt -r requirements-google-connections.txt -r requirements-data-sources.txt -r requirements-postgres.txt pytest packaging
npm ci --prefix frontend
```

Python pins are platform-specific constraints, not hashes of every downloaded wheel. `pip check` and the dependency-lock gate validate installed compatibility and exact installed versions. Frontend installation uses `package-lock.json`. Optional profiles use the same Python constraint set.

## Mandatory local release gates

Use a private disposable PostgreSQL DSN; do not point the test DSN at production. The existing fixture creates and drops isolated schemas.

```bash
python -m scripts.check_architecture
python -m scripts.release_gate --postgres --evidence .local/release-gates
python -m scripts.frontend_release_gate --evidence .local/frontend-gates
```

The backend gate requires architecture, contracts, lock compatibility, `pip check`, focused execution/authorization/reliability/persistence/reference tests and PostgreSQL checks when `--postgres` is selected. Activation requires the PostgreSQL receipt as well; omitting it cannot qualify a normal deployment. The frontend gate requires trace tests, types, focused lint and production build, fingerprinting its source and lockfile.

`tests/test_phase4_architecture.py` introduces a forbidden import only in an isolated source fixture, verifies rejection, removes it and verifies acceptance. It also verifies that a fabricated incomplete gate receipt cannot authorize release activation.

The local activation gates remain mandatory. `.github/workflows/stabilization.yml` runs the same backend/PostgreSQL and frontend gates on pull requests and stabilization/main/master pushes. Adding hosted CI was initially rejected by automatic approval review; the user subsequently explicitly approved the configured GitHub destination and named actions. Configuration, publication and an actual successful hosted run are distinct facts; inspect recorded publication/CI evidence before claiming remote success.

## Reproducible variants and release integrity

The live baselines have materially different shared, Simpsons, Subway and frontend sources. `deployment/variants/index.json` records reviewed source manifests and versioned patches against the canonical Git revision. These are compatibility overlays, not tenant credential/configuration files. They preserve existing business behavior while common infrastructure fixes are consolidated in canonical code. Long-term elimination of unnecessary variant drift remains maintenance work.

```bash
python -m scripts.release_artifacts --revision COMMIT_SHA --variant subway --destination .local/reproduced-subway --gate /absolute/path/to/subway-gates/gate.json
```

The exporter uses an exact commit, checks patch and file hashes, and rejects missing, failed or stale backend gate receipts. The deployment activation script additionally validates frontend source/build receipts, all candidate hashes and the previous live service configuration before stopping services. Activation never proceeds after a critical execution, authorization or integrity gate failure.

Private credentials, databases, backups and mutable operational logs remain outside source manifests and publication. Runtime private configuration resolves `BUILDER_PROJECT_ROOT`; contract schemas resolve from the actual release directory. No production database migration or credential rotation is part of this release.
