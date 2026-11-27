# Foundation stabilization and execution correctness — Phase 1

Implementation date: 27 November 2026. Scope: existing Python application only. No frontend changes, deployment, live credential rotation, live model requests or external provider writes were performed.

## Result and compatibility

Phase 1 local implementation is COMPLETE after the focused checks recorded below. This is not production qualification. Manager UI acceptance and live integration quality remain unexecuted manual checks.

Confirmed defects and corrections:

- Error branches called the completion finalizer and subsequently emitted failure. Finalization now records one failed terminal outcome while selecting the recovery edges. Connected action state stays failed. Technical graph completion remains API-compatible; a completed graph containing failed steps reports a partial achieved outcome and a nonzero failure count.
- Runtime worker dispatch swallowed exceptions and reset health to ready. Dispatch now distinguishes advanced, deferred, denied and failed outcomes, counts only persisted progress, logs sanitized correlated failure metadata and exposes degraded health plus counters through the existing supervisor/worker-health projection. Business failures do not kill workers.
- Inputs were resolved repeatedly around observation, approval, preflight and dispatch. Failed retry attempts also record their own terminal failure, and the durable invocation-outcome guard rejects duplicate/opposite terminal events. Agent/tool inputs now freeze in scoped run storage with a digest before observation or approval. Authorization, resource checks, dispatch and effect recording consume that same payload. Live plan deadlines and Calendar intent are still checked without recomputing it. Safe retries retain it; validated replans discard unfinished pins and explicit changed-dependency recovery invalidates affected inputs. Corrupted pins fail explicitly.
- Effect identity previously depended on payload, collapsing distinct steps. New runs use an identity derived from run, workflow digest, logical step and tool, with a separately stored payload digest. Retries reuse the effect, distinct steps remain distinct, and payload conflicts fail. Historical runs keep their original journal keys; a legacy receipt belonging to another step blocks for reconciliation instead of replaying or silently completing it. Unknown effects remain unresolved.
- Saves lacked an explicit snapshot-version guard. Saves now compare-and-swap state_version in the existing transaction; old documents begin at version zero. Existing leases, current-authority checks, PostgreSQL row/advisory locks and cancellation remain in force. Rejected saves roll back corresponding events.
- Overview used shared historical source metadata before resolving the objective dataset. It now resolves before discovery/selection and passes the exact source pin into existing action preparation. Recurring modeled assessments now use the already-existing bounded assessment consent helper and runtime scope checker. No ownership check or source grant was weakened and no dataset IDs were added.

## Changed files

| Files | Purpose |
| --- | --- |
| `runtime/graph.py`, `runtime/service.py`, `runtime/action_plans.py` | Truthful finalization, frozen inputs, journal identities, state CAS and invocation/event diagnostics |
| `runtime/worker.py`, `workflow_api/worker_control.py` | Dispatch classification and existing health projection |
| `runtime/recovery.py`, `workflow_api/workflow_adaptive.py` | Preserve retry pins, invalidate reviewed replacements and expose partial outcomes |
| `shared/operational_logging.py` | Standard-library logging setup, bounded metadata, correlation and process-safe rotation |
| `workflow_api/main.py`, `workflow_api/live_providers.py` | Startup configuration and HTTP correlation/timing |
| `planner/service.py`, `workflow_api/overview_automation.py` | Planning boundaries and owned source/consent integration |
| `workflow_api/business_planning.py`, `workflow_api/subway_queries.py`, `workflow_api/data_queries.py` | Knowledge, source resolution/selection and query diagnostics |
| `scripts/subway_archive_analysis.py` | Instrument the existing archive-reading operation; no new conversion feature |
| `.env.example`, `.gitignore`, `requirements.lock.txt` | Configurable logs, generated-output exclusions and exact Python dependency constraints |
| `tests/test_foundation_execution.py`, `tests/test_foundation_postgres.py`, `tests/test_runtime.py`, `tests/test_execution_controls.py` | Targeted invariants and corrected distinct-operation expectation |
| `openspec/changes/foundation-execution-correctness/` | Scoped design, requirements, tasks and verification |

## Logs

Default directory: repository `.local/logs/`. Each process writes `builder-<PID>.txt` with UTC timestamps. A handler inherited through fork switches to the child PID before writing. Different processes never rotate the same file.

| Setting | Default |
| --- | --- |
| `BUILDER_LOG_DIR` | Repository `.local/logs` when absent; an explicit relative setting is relative to launcher working directory |
| `BUILDER_LOG_LEVEL` | INFO |
| `BUILDER_LOG_MAX_BYTES` | 10485760 (10 MiB) |
| `BUILDER_LOG_BACKUPS` | 5 rotated files per process |

Files are private (0600); new directories use 0700. Retention is bounded per process. Across process restarts, the operator must apply an age/total-storage policy to old PID files; the application does not delete another process's logs or backups. Third-party DEBUG logging is not enabled by this setup.

Example sanitized format (illustrative identifiers):

```text
2026-11-27T10:00:00.123Z | INFO | runtime.service | service.py:381 | invoke_guarded | event="tool.invocation.started" | run_id="run_example" | status="running" | workspace_id="workspace_example"
```

Applicable fields include component/module, source file/line/function, request/correlation/workspace/run/step/invocation/operation IDs, attempt, duration, error code/type, payload digest, controlled result reference and record count. Coarse boundaries cover API, interpretation/planning, knowledge retrieval, source resolution/selection, query execution, agents/tools/delegation through the runtime, worker dispatch and recovery. Database transaction diagnostics retain duration/category without SQL or values. The existing archive reader logs its operation, not file contents.

Operational logs contain allowlisted scalar metadata. Inputs, row values, unrestricted previews, credentials, model reasoning and exception locals/tracebacks are excluded from the text sink. Known credential patterns are redacted. Existing controlled results and scoped run payloads remain inspectable through their authorized application boundaries.

Database events remain authoritative. A mirrored event log says `status="pending_commit"` because it can precede transaction commit; a rollback does not make that line proof of a committed transition. Invocation completion describes the provider boundary, not overall workflow/business success.

```bash
cd /home/raf/agentic-ai-builder
find .local/logs -maxdepth 1 -type f -name 'builder-*.txt' -print
tail -F .local/logs/builder-<PID>.txt
```

Replace `<PID>` with an actual filename returned by `find`. Filter a run with `rg -F 'run_<actual-id>' .local/logs/`. Do not copy unrestricted artifacts into log files.

## Reproducible setup

Verified environment: Python 3.12.3, Node 22.23.3, Linux. Existing manifests and frontend package lock were preserved; no dependency upgrade was applied to the running environment.

`requirements.lock.txt` pins all 157 resolved backend/runtime/data-source/Google/PostgreSQL/test dependencies. It is a pip constraints file, used alongside the existing requirements profiles. The installed cryptography 50.0.2 violated the existing Google profile's `<47` ceiling. The lock selects compatible 46.0.7; this version was installed only in the disposable clean environment and passed its checks. The active environment was left unchanged.

```bash
cd /home/raf/agentic-ai-builder
python3.12 -m venv .local/phase1-venv
.local/phase1-venv/bin/python -m pip install -c requirements.lock.txt \
  -r requirements-runtime.txt -r requirements-data-sources.txt \
  -r requirements-google-connections.txt -r requirements-postgres.txt pytest
.local/phase1-venv/bin/python -m pip check
```

Use that environment for a new local checkout. Preserve live service environments until an authorized rollout. Pins are platform-qualified versions, not a cross-platform or package-hash lock. Deliberate future dependency updates require re-resolution and relevant checks.

The frontend's existing `package-lock.json` and `.npmrc` passed isolated `npm ci --dry-run --ignore-scripts --offline`; no frontend install, build or test suite was run in the active tree. Normal clean frontend setup remains `cd frontend && npm ci` using the documented Node version and checked-in npm settings.

## Repository/security baseline

Reviewed executable entry points: `workflow_api.main:app`, `scripts/run_live_backend.py`, `scripts/run_builder_worker.py`, `scripts/run_simpsons_backend.py`, and `scripts/subway_client.py`. Runtime, planner, registry, storage, connector, contract and focused test boundaries were inspected before edits.

Precise ignore rules already protect private configuration, caches, temporary databases and local business datasets. Duplicate dataset ignore entries were removed and generic generated coverage/build/log output rules added. Required archives, migrations, fixtures, ontology and business datasets were retained. No generated directory was deleted because active use could not safely be excluded; no removal was necessary for the fixes.

Value-free credential-pattern audit: 5,413 initial Git blobs, including bounded ZIP members, followed by 10 unique initially excluded/large objects streamed in bounded memory (1,739,532,717 bytes in that follow-up). No objects remain excluded from that follow-up. Initial candidates were reviewed as URI templates/test fixtures, the intentional secret-redaction fixture, or embedded package-integrity text. The large-object follow-up found zero candidates. No confirmed exposed live credential or sensitive current artifact was identified for removal or administrator rotation. Provider validity was not queried, and pattern scanning cannot prove arbitrary secret absence. No history rewrite or live credential rotation occurred. Historical business archives remain protected data and were not deleted.

Successful test transcripts are retained privately under `.local/foundation-phase1/verification/`.

Private value-free audit details: `.local/phase1-security-audit.json` (0600). No credential values appear in the report.

## Executed verification

All provider behavior in these tests uses controlled transports/fixtures. Suites overlap and must not be summed. Final successful invocations below had zero failed and zero skipped tests; the filtered PostgreSQL follow-up deselected eight unrelated cases.

| Selection | Result |
| --- | --- |
| Runtime + execution controls + dataset-runtime | 85 passed; 18 passing subtests |
| New invariants + workers + delegated tools + dataset routing/lifecycle | 74 passed |
| Runtime/delegation/recovery/Subway follow-up | 84 passed; 2 passing subtests |
| Final worker/logging/distributed checks | 40 passed |
| PostgreSQL state/CAS and existing worker/recovery boundaries | 15 passed |
| Clean locked environment: final logging/foundation invariants | 12 passed |
| Clean locked environment: foundation plus failure branch | 13 passed; 2 passing subtests |
| Final frozen-validity/Calendar checks | 25 passed |
| Final terminal-attempt/retry/delegated-tool checks in clean environment | 32 passed; 2 passing subtests |
| Final clean PostgreSQL CAS/worker follow-up | 7 passed; 8 deselected |
| Final PostgreSQL duplicate-terminal guard | 1 passed |
| Final rotation permissions/fork/dispatch logging check | 3 passed; 9 deselected |

The 84-test follow-up ran before two final worker/fork tests were added; those are included in subsequent worker and clean-environment runs. Initial debug checks exposed the old duplicate-effect expectation, missing recurring consent wiring, and a PostgreSQL JSON text/numeric cast mismatch in the new CAS query. Each was corrected and its affected selection rerun successfully; these initial failures are not reported as passes.

Commands executed from the repository root (the interpreter is `.venv-integrations/bin/python` unless explicitly shown):

```bash
.venv-integrations/bin/python -m pytest -q tests/test_runtime.py tests/test_execution_controls.py tests/test_subway_dataset_runtime.py --tb=short --disable-warnings
.venv-integrations/bin/python -m pytest -q tests/test_foundation_execution.py tests/test_phase2_workers.py tests/test_delegated_tools.py tests/test_subway_dataset_routing.py tests/test_subway_dataset_lifecycle.py --tb=short --disable-warnings
.venv-integrations/bin/python -m pytest -q tests/test_foundation_execution.py tests/test_runtime.py::FailureBranchTests tests/test_dynamic_delegation.py tests/test_agent_memory_recovery.py tests/test_subway_dataset_runtime.py --tb=short --disable-warnings
.venv-integrations/bin/python -m pytest -q tests/test_foundation_execution.py tests/test_phase2_workers.py tests/test_distributed_execution.py --tb=short --disable-warnings
```

Final additional commands (using `/tmp/praxi-phase1-clean-env/bin/python`):

```bash
/tmp/praxi-phase1-clean-env/bin/python -m pytest -q tests/test_foundation_execution.py tests/test_calendar_action_routing.py tests/test_calendar_accuracy_integration.py --tb=short --disable-warnings
/tmp/praxi-phase1-clean-env/bin/python -m pytest -q tests/test_foundation_execution.py tests/test_runtime.py::RetryTests tests/test_runtime.py::FailureBranchTests tests/test_delegated_tools.py --tb=short --disable-warnings
/tmp/praxi-phase1-clean-env/bin/python -m pytest -q tests/test_foundation_execution.py -k 'logging or worker_dispatch' --tb=short --disable-warnings
```

PostgreSQL used a disposable PostgreSQL 16 cluster with a private Unix socket, no TCP listener, fresh schema per fixture, and no connection to existing application databases. `BUILDER_TEST_POSTGRES_DSN` was supplied to the process without printing credentials. The exact selectors were:

```bash
.venv-integrations/bin/python -m pytest -q \
  tests/test_foundation_postgres.py::FoundationPostgresTests::test_concurrent_saves \
  tests/test_foundation_postgres.py::FoundationPostgresTests::test_stale_state_event_rollback \
  tests/test_phase2_postgres_concurrency.py::test_postgres_race_and_recovery_boundaries \
  --tb=short --disable-warnings
```

The final clean PostgreSQL follow-up used the same three selectors above with `-k 'concurrent_saves or stale_state_event or stale_dispatch or expired_runtime or api_execute or waiting_approvals or scheduler_claims'`. The duplicate-terminal guard used `tests/test_foundation_postgres.py::FoundationPostgresTests::test_duplicate_terminal_attempt` alone. Both used the clean interpreter and the private test DSN.

Clean installation used `/tmp/praxi-phase1-clean-env`. That environment ran `pip check`, an offline dry-run against all locked profiles, foundation tests, and the final PostgreSQL follow-up. It is disposable, not a service environment.

Also passed: `scripts/validate_contracts.py`, scoped strict OpenSpec validation, Python compile/import/API startup checks, existing archive CLI `--help`, and `git diff --check`. Deprecation warnings for existing JSON Schema/FastAPI APIs remain; no unsupported claim of zero warnings is made.

## Manager acceptance — manual, not executed

Use a staging instance running this source with its correctly isolated client configuration and permitted read-only sources. The currently hosted application has not been updated by this task. Do not use production configuration copies that still point at live application/auxiliary stores.

### UI: Simpsons

Sign into the Simpsons staging account, open Overview and submit:

```text
Find complaints with operating hours between 0 and 100 inclusive. Calculate the count, minimum, maximum and average operating hours, and prepare an evidence-backed report. Do not perform external actions.
```

Inspect the existing execution/history view. Confirm the inclusive filter, independently check the count/min/max/average against the authorized source, verify evidence references and any coverage limitations, and inspect step outcomes. No external action should be proposed or executed. A failed required action must not be converted into success by a report. Search the matching run ID in the backend text log and compare it with persisted `/runs/{run_id}/events`.

### UI: Subway

Sign into the Subway staging account, open Overview and submit:

```text
Summarize purchase-order counts and values by status and currency using the latest available authorized dataset. Prepare an evidence-backed report without performing external actions.
```

Verify authorized dataset resolution, the pinned dataset/version, separate currency groups, source evidence, and truthful execution status. Historical sources must retain their historical qualification. No foreign dataset may be substituted. Changing the active dataset later must not repin the saved workflow. Compare logs for `source.resolve`, `source.selection`, planning and invocation/final-state events with persisted events.

### Backend startup and health

For a blank local development store, without installing client data or configured provider adapters:

```bash
cd /home/raf/agentic-ai-builder
mkdir -p .local/phase1-manual
BUILDER_DEV_AUTH=1 BUILDER_DEV_ROLES=admin BUILDER_RUNTIME_ENABLED=1 \
BUILDER_RUNTIME_WORKER=1 BUILDER_DATABASE_URL="$PWD/.local/phase1-manual/workflows.sqlite3" \
BUILDER_LOG_DIR="$PWD/.local/phase1-manual/logs" \
.venv-integrations/bin/python -m uvicorn workflow_api.main:app --host 127.0.0.1 --port 18080
```

This development launcher uses the built-in runtime worker. Missing configured adapters must block rather than fabricate results; a blank store cannot demonstrate customer source answers. HTTP health endpoints are authenticated. For a direct loopback development check, fetch `/session` and pass its cookie explicitly because the browser cookie is scoped to the frontend proxy path:

```bash
.venv-integrations/bin/python - <<'PY'
import httpx
with httpx.Client(base_url='http://127.0.0.1:18080') as client:
    session=client.get('/session'); session.raise_for_status()
    value=session.cookies['builder_dev_session']
    response=client.get('/worker-health', headers={'Cookie':'builder_dev_session='+value})
    response.raise_for_status()
    print(response.json())
PY
```

The configured application has the existing supervised worker path and persists component health. To run its API and worker separately, first supply an operator-prepared staging environment whose main/auxiliary stores, client identity and source restrictions are isolated, then use the actual launchers:

```bash
BUILDER_PROCESS_ROLE=api .venv-integrations/bin/python scripts/run_live_backend.py --port 18080
.venv-integrations/bin/python scripts/run_builder_worker.py
```

For Simpsons, the existing launcher is `scripts/run_simpsons_backend.py --config <operator-prepared-staging-config> --role api` (or `--role worker`). For Subway it is `scripts/subway_client.py --config <operator-prepared-staging-config>`. Angle-bracket arguments are required operator inputs, not files created by this change. Never point these commands at live configurations as part of local acceptance.

For supervised staging, `/worker-health` reports `RuntimeWorker` component state, last_error and advanced/deferred/denied/failed counts. The lightweight development factory does not install the configured supervisor's worker group, so its durable component list may be empty; the deterministic regression verifies the actual supervisor projection.

Failure/idempotency/CAS checks without external actions:

```bash
.venv-integrations/bin/python -m pytest -q tests/test_foundation_execution.py tests/test_runtime.py::FailureBranchTests tests/test_execution_controls.py::test_identical_external_actions_on_distinct_nodes_have_distinct_receipts
```

Logs plus committed events should explain a failed attempt, while the journal tests demonstrate same-operation receipt reuse, separate intentional effects, payload conflict rejection, unknown-effect blocking, and preservation of historical receipts.

## Limits and remaining work

Deployment was subsequently authorized and completed as recorded below. Full frontend/repository suites, live provider qualification and performance benchmarks were not run. The clean environment and PostgreSQL tests prove the stated invariants, not production throughput, availability, multi-host failures or output quality. Cross-platform dependency qualification, age-based log collection, real-provider reconciliation and later roadmap phases remain outside this implementation.

## Authorized deployment — November 27, 2026

Activated at **15:03:31 UTC** on the server serving
<https://praxi.bellcorpstudio.com>. Release directory:
`.local/foundation-phase1-release-20261127T144943Z`.

The shared API, shared worker, Simpsons backend and Subway backend now run from
separate release candidates with a dedicated locked virtual environment. The
existing frontend process/build is retained. Candidates merge the foundation
changes into each actual live release, preserving their existing differences,
including public-search recovery and Subway approval restoration. They are not
identical copies of the repository source.

Compatibility testing caught changed upstream evidence being ignored by frozen
inputs. Connected actions now fingerprint their dependency outputs as well as
the frozen payload. A later evidence change blocks execution without resolving
a replacement payload. The existing Subway changed-email test now passes, and
a generic dependency-integrity regression was added to repository tests.

Final candidate checks, using the release environment:

| Candidate | Observed result |
| --- | --- |
| Shared | 19 passed, 2 subtests passed |
| Simpsons, including retained search recovery | 26 passed, 2 subtests passed |
| Subway, including retained approval restoration and search recovery | 38 passed, 2 subtests passed |
| Repository foundation regression after dependency fix | 15 passed |

The selections overlap; do not sum these as unique tests. Existing deprecation
warnings remain. The release environment also passed `pip check`.

All four backend services were stopped gracefully before taking 10 consistent
SQLite backups covering the three application stores and existing top-level/native
connector stores. Every backup passed `quick_check`; selected runtime, workflow,
client-isolation, source-binding and receipt table counts did not decrease after
activation. Counts are a bounded preservation check, not full row equivalence.
Private service configuration snapshots and backup hashes are retained in the
release. No database rollback or credential change was performed.

Observed after activation:

- All four backend services active, with effective release paths verified.
- Authenticated `/session`, `/worker-health`, `/workflows`, `/runs` and
  `/data-sources` returned 200 for each backend; current worker heartbeats active.
- Unauthenticated and foreign-client session requests rejected for both clients.
- Public `/login` returned 200, unauthenticated `/app` redirected to login, and
  unauthenticated `/api/backend/session` returned 401.
- Operational `.txt` files present with mode 0600. Shared logs resolve to
  repository `.local/logs`; client logs resolve through their retained `.local`
  directories. Each process has its own file.
- Frontend PID unchanged. Existing Subway schedules resumed through the normal
  worker; the smoke test did not submit workflows or provider writes.

Historical stale worker rows remain in the health response. Current runtime and
scheduler components reported ready; data-source components were active and
investigation components reported starting at the sampled check. This is not a
claim that every component completed a full workload/soak test.

Private evidence: `manifest.json`, `deployment-before.json`,
`deployment-result.json`, `read-only-smoke.json`, `state-count-verification.json`,
`*-release-final.log`, `locked-install.log` and `backups/` under the release.
The release also retains the executed deployment and smoke scripts.

Rollback service configuration by removing only
`~foundation-phase1.conf` from the four affected service drop-in directories,
reloading systemd and restarting those backend services. This restores their
previous code/interpreter paths. Do not overwrite databases with predeployment
backups after subsequent work; data restoration requires a separate decision.

Authenticated public browser acceptance remains **NOT RUN**. Automatic approval
review rejected a proposed check that would extract the live frontend signing
secret and create sessions. That approach was removed; normal login is required
for the remaining acceptance checks. See the
[full frontend acceptance instructions](testing/foundation-phase1-frontend-acceptance.md)
and the existing 216-case manual pack.
