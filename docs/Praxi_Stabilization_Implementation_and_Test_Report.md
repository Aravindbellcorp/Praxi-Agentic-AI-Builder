# Praxi stabilization: implementation, deployment and test report

Recorded work date: 27 November 2026. Updated through the public-search dependency/UI and timing fixes recorded in sections 23–24. Times in deployment evidence and application logs are UTC.

## 1. Status and scope

Phase 1 foundation stabilization, Phase 2 unified execution, Phase 3 fault tolerance/recovery/observability and Phase 4 architectural cleanup/release gates were implemented and deployed. SQLite writer contention and stale Registry assignment recovery fixes were retained. Subsequent public-search dependency, failure presentation and timing fixes were deployed across the backend variants and frontend as recorded in sections 23–24. The reported Purchasing Exceptions Briefing now completes its assessment, public research and briefing preparation and pauses for approval, with zero external action-effect records. Genuine read-only workflows completed for Simpsons and Subway. The seven failures recorded during Phase 2 were addressed during Phase 3. Full authenticated browser acceptance, load/soak testing and production external-write qualification remain incomplete.

Phase 4 implementation, deployment and acceptance evidence is recorded in sections 17–22. Sections 2–9 retain the Phase 1/2 implementation and historical evidence. Sections 11–14 cover Phase 3 and the subsequent fixes; sections 10, 15 and 16 retain the earlier remaining-work and operational notes. Sections 17–22 retain Phase 4 deployment/acceptance; sections 23–24 supersede them for the latest fixes and operational release. Test counts refer to overlapping selections and must not be added together.

This document consolidates work and tests already performed in this session. It does not declare the entire roadmap complete or treat proposed frontend tests as executed tests. Creating this report did not redeploy or change application behavior. Service states below describe the recorded deployment verification, rather than a new uptime check.

## 2. Phase 1: foundation stabilization

### Execution correctness

- Freeze invocation inputs and record their digest so execution and approval refer to the actual payload.
- Track connected dependency outputs and their digests to detect changed execution inputs.
- Guard terminal attempts against late or stale updates.
- Use state versions and compare-and-swap persistence to prevent stale workers from overwriting newer state.
- Separate operation identity from payload digest in action receipts. Preserve completed receipts and block conflicting reuse or unsafe replay when an external effect is unknown.
- Improve recovery and worker dispatch reporting so recorded completion reflects execution outcomes.
- Improve source-pin resolution in Overview planning and dependency integrity checks.

These safeguards reduce stale-state overwrites, mismatches between approved and executed inputs, and duplicate effects during retries. They do not establish an unconditional exactly-once guarantee for every external provider.

### Operational logging

Implemented a Python logging sink in `shared/operational_logging.py` with:

- UTC date and time, severity, module, source filename and line, and function name.
- Structured execution metadata such as workspace, run, step, invocation, attempt, operation, correlation and request identifiers.
- Duration, status and error code where emitted by the instrumented operation.
- One private rotating `.txt` log per process, with configurable level, size and retention.
- Sanitized and bounded metadata; raw provider payloads, secrets and unrestricted exception details are excluded from this sink.

This supports tracing instrumented operations through the application. It does not automatically log every Python function or dump the contents of every input file. Durable database execution events remain the execution audit authority.

### Phase 1 deployment and tests

Release directory: `.local/foundation-phase1-release-20261127T144943Z/`.

Final release test logs record:

| Candidate | Result | Evidence file |
|---|---|---|
| Shared backend | 19 passed; 6 warnings; 2 subtests passed | `shared-release-final.log` |
| Simpsons | 26 passed; 6 warnings; 2 subtests passed | `simpsons-release-final.log` |
| Subway | 38 passed; 7 warnings; 2 subtests passed | `subway-release-final.log` |

These selections overlap. Earlier development runs contained failures that were corrected before the final release checks. The release also contains dependency installation, deployment, read-only smoke and state-count verification evidence.

## 3. Phase 2: unified execution and communication contracts

### Shared execution boundary

Added `runtime/executors.py` with a common invocation executor and agent/tool executors. Registered workflow invocations now share validation, authorization, persistence, dispatch and result handling while retaining the existing owning runtime guards.

The boundary performs the following sequence:

1. Validate the versioned request, exact input digest and input schema.
2. Reject secret-bearing values detected by the existing safety checks.
3. Check authorization and persist execution start.
4. Recheck authorization before dispatch through the existing guarded execution path.
5. Recheck authority and validate the result before recording success.
6. Persist a typed completed, failed or waiting result with references, digests and available lineage.

Pending queries remain waiting rather than being mislabeled as successful. Cached action receipts are not logged as fresh provider dispatches. Existing cancellation, approval, budget, lease and action-journal behavior remains part of execution.

### Versioned contract

Added `shared/contracts/execution-invocation-v1.json` and registered it through `registry/contracts.py`. The existing `shared/contracts/` directory remains the authoritative contract source.

Requests carry execution kind, workspace, run, step, invocation and parent identifiers; attempt; registered capability ID/version; input reference/digest; authority context; limits; operation identity; and source lineage. Results use defined statuses and typed errors, including retryability, with controlled output references rather than an unrestricted payload dump.

Execution requests/results are retained in additive run JSON metadata, with durable `execution.started` and `execution.result` events. Existing contract versions were not replaced.

### Runtime and planner integration

| File | Change |
|---|---|
| `runtime/graph.py` | Route tool preparation through the shared executor and pass frozen input and schema information into agent execution. |
| `runtime/service.py` | Integrate shared executors with guarded dispatch, fresh tool authorization, ownership fences and durable contract/result persistence. |
| `runtime/delegation.py` | Route delegated model/tool execution through the common boundary and retain parent invocation relationships. |
| `workflow_api/business_investigations.py` | Apply the shared contract boundary to agent and retrieval execution while retaining case lifecycle, scheduler and existing control-node timeout behavior. |
| `planner/validation.py` | Check output mapping types against known target input types; allow compatible integer-to-number mapping. |
| `workflow_api/live_providers.py` | Detect duplicate registrations, provide registered input schemas and report adapter readiness. |
| `workflow_api/main.py` | Add authenticated `GET /execution-adapters` diagnostics. |
| `shared/operational_logging.py` | Carry parent invocation IDs through the existing log context. |
| `scripts/validate_contracts.py` | Validate the new execution contract and definitions. |
| `tests/test_unified_execution.py` | Add focused execution, registration, mapping and adapter checks. |
| `tests/test_business_investigations.py` | Verify scoped canonical requests and completed results alongside existing checks. |

Adapter diagnostics distinguish static side effects from workflow-scoped effects. A workflow-scoped adapter remains discoverable while the bound workflow's actual effect still goes through existing approval controls. Missing, invalid or incompatible static registrations are reported rather than silently accepted.

Source/configuration discovery, trigger polling and authorized case-evidence reads remain specialized non-runtime helpers. This work did not replace every connector call throughout the repository.

## 4. Phase 2 deployment and state preservation (historical)

Final release directory:

```text
/home/raf/agentic-ai-builder/.local/unified-phase2-release-20261127T155305Z
```

Release ID: `unified-phase2-release-20261127T155305Z-439613697917`.

Base commit: `ad603ac6bd7e1351d50cb829bf0c7a5f0ef92d2c`.

Changes were deployed from isolated release copies. No new Git commit was created or published as part of this deployment.

| Service | Recorded result | Release application directory |
|---|---|---|
| `agentic-builder-backend.service` | Active | `shared/app` |
| `agentic-builder-worker.service` | Active | `shared/app` |
| `agentic-builder-simpsons.service` | Active | `simpsons/app` |
| `agentic-builder-subway.service` | Active | `subway/app` |

Phase 2 did not change or rebuild the frontend. The existing frontend, nginx and Subway Mongo service were retained. Dependencies reuse the locked Phase 1 environment. No database DDL migration was introduced; the new request/result fields are additive JSON metadata.

Deployment preservation checks recorded:

- Ten consistent SQLite backups, with integrity checks, and private service configuration snapshots.
- All original saved workflow revisions unchanged against the final preactivation backups: 85,189 shared, 114 Simpsons and 111 Subway revisions.
- Client isolation and source-binding rows unchanged in those three workflow databases.
- Selected persisted row counts retained across ten databases.
- Original schedule configurations preserved: 10 Simpsons and 22 Subway schedules; no original shared schedules.
- Final deployed source hashes checked against the release manifest.

Authenticated direct API checks returned HTTP 200 for session, worker-health, workflow, run, data-source and adapter diagnostics. Current worker heartbeats were active; historical stale worker records remain in the health response. Public login returned 200 and unauthenticated access checks behaved as expected. Authenticated public browser acceptance was not run.

## 5. Automated Phase 2 testing actually completed

Counts below belong to individual test selections. They overlap and must not be added into one unique-test total. Warning counts are retained because these were not warning-free runs.

| Selection | Recorded result | Evidence in final release |
|---|---|---|
| Execution boundary, business investigation and live provider checks | 36 passed; 218 warnings | `final-boundary-tests.log` |
| Dispatch safety: approvals, expiry, cancellation, authority revocation and distinct actions | 6 passed; 2 warnings | `dispatch-safety.log` |
| Foundation persistence against disposable PostgreSQL 16 | 6 passed; 2 warnings | `postgres-tests.log` |
| Final shared unified execution tests | 6 passed; 2 warnings | `final-shared-tests.log` |
| Final Simpsons unified execution tests | 6 passed; 2 warnings | `final-simpsons-tests.log` |
| Final Subway unified execution tests | 6 passed; 2 warnings | `final-subway-tests.log` |
| Broader source/startup selection | 96 passed; 1 failed; 226 warnings | `source-startup-tests.log` |
| Broader domain/schedule selection | 60 passed; 1 failed; 6 warnings; 2 subtests passed | `domain-schedule-fixes.log` |
| Unified execution plus integrated procurement | 11 passed; 5 failed; 86 warnings | `scoped-adapter-tests.log` |

PostgreSQL checks covered retry/concurrent state updates, stale-event rollback and terminal guards. The disposable PostgreSQL cluster was stopped after testing. Contract validation and whitespace/diff checks also passed.

During implementation, focused checks exposed issues involving receipt-conflict priority, durable event association, enriched investigation output validation, control-node timeout compatibility and workflow-scoped adapter discovery. These were corrected and affected checks rerun. Final passing selections above reflect those corrections.

### Seven failures recorded during Phase 2 (subsequently addressed)

1. `tests/test_overview_automation.py::test_registered_sheet_updates_remain_subject_to_explicit_update_intent`: the minimal legacy contract fixture lacks operation semantics used by the existing implementation. The relevant `allowed_write` implementation was verified unchanged against the base implementation.
2. `tests/test_simpsons_recurring_queries.py::test_real_router_paraphrase_excludes_public_synthesis_from_internal_scope`: punctuation mismatch in the expected internal goal. The relevant implementation was unchanged.
3. `tests/test_integrated_procurement.py::IntegratedTests::test_master_cannot_skip_required_reviews`.
4. `tests/test_integrated_procurement.py::IntegratedTests::test_native_prompt_to_approved_sends_and_tracking`.
5. `tests/test_integrated_procurement.py::IntegratedTests::test_parent_disable_stops_coordinator`.
6. `tests/test_integrated_procurement.py::IntegratedTests::test_rejected_send_never_submits`.
7. `tests/test_integrated_procurement.py::IntegratedTests::test_unknown_send_is_frozen_and_not_replayed`.

All five procurement failures were reproduced on an isolated Phase 1 baseline. Their evidence is in `procurement-phase1-baseline.log` and `procurement-phase1-baseline-rest.log`. These tests used mocked providers; they did not send live procurement emails. None of these failures was hidden by weakening an assertion. They were subsequently addressed during Phase 3; all seven selected checks passed. Section 11 explains the test-fixture and expectation corrections. This historical section retains the failures rather than presenting the original Phase 2 selections as all passing.

## 6. Genuine live read-only workflow verification

| Tenant | Workflow ID | Run ID | Result |
|---|---|---|---|
| Simpsons | `cw_20e717e10bc51b02a5f421e7` | `run_68d654bc0c994e7da464aeda7c3a6899` | Completed |
| Subway | `cw_f4493c612021e8e0ffb54e23` | `run_fd430559912c4525a3ad40d2422bcbc1` | Completed |

Simpsons counted complaint tickets grouped by recorded status and produced an evidence-backed report. Subway retrieved up to five authorized purchasing records and produced a summary. These were genuine reads and model execution, rather than fixture-only tests. Each run retained four execution contract records and three output references. The external action journal recorded zero confirmed external effects for both runs; external writes were disabled.

Correlation IDs:

```text
Simpsons: phase2_verify_simpsons_20261127T155154
Subway:   phase2_verify_subway_20261127T154759
```

The live runs completed on the initial Phase 2 release. The final release changed adapter-discovery diagnostics. The execution and tool-preparation method AST hashes were checked as identical across those releases, and final health/source checks passed. The live workflows were not rerun after that diagnostic-only patch.

### Important verification limitations

- The original Simpsons operating-hours request required clarification because possible source fields did not establish an approved business meaning. The status-count run does not prove the operating-hours calculation.
- Existing saved Simpsons workflows were rejected for stale source/query metadata. Their validation was not bypassed. A fresh verification workflow was saved and run after explicit user approval.
- An initial Subway verification attempt tried to execute before saving its prepared workflow and returned `WORKFLOW_NOT_FOUND`. The verification sequence was corrected; the completed run above used an existing valid saved workflow.
- Saving a fresh production verification workflow was initially rejected by automatic approval review as a persistent mutation. The user subsequently explicitly approved saving and running the specified Simpsons workflow. No blanket production-write qualification is implied.

## 7. Log format and how to inspect logs

The implemented format is:

```text
UTC timestamp | LEVEL | module | file.py:line | function | structured key=value fields
```

Important execution events include `execution.contract.validated`, `execution.provider.dispatch` and `execution.result.validated`. Match a run or correlation ID across events to follow the work. An ERROR event should be investigated together with the persisted run result, rather than treated as successful completion.

The default filename is `.local/logs/builder-<PID>.txt` inside the running application's state directory. Discover the current process and follow its log:

```bash
service=agentic-builder-simpsons.service
app="$(systemctl show "$service" --property=WorkingDirectory --value)"
pid="$(systemctl show "$service" --property=MainPID --value)"
tail -n 100 -F "$app/.local/logs/builder-$pid.txt"
```

Use `agentic-builder-subway.service` for Subway, `agentic-builder-backend.service` for the shared API, or `agentic-builder-worker.service` for the worker. Press Ctrl+C to stop following. Recompute the PID and filename after a restart.

Configuration is available through `BUILDER_LOG_DIR`, `BUILDER_LOG_LEVEL`, `BUILDER_LOG_MAX_BYTES` and `BUILDER_LOG_BACKUPS`. Defaults are INFO, 10 MiB per file and five rotated backups. The directory default is the application's `.local/logs`. Log files are created with private permissions.

Sanitized examples from the actual live runs are retained in `simpsons-correlated-log-examples.txt` and `subway-correlated-log-examples.txt` inside the final release. Raw datasets are not dumped into operational logs. The logs show source file/function for emitted events, rather than an exhaustive trace of every function in every file.

## 8. Frontend acceptance still to perform

Open <https://praxi.bellcorpstudio.com/login> and sign in normally. Use separate browser profiles for Simpsons and Subway to check tenant isolation.

### Inspect completed runs

Locate the two run IDs in section 6 through the workflow/run history. Confirm completed status, node timeline, available report and evidence references. Refresh the page and verify the same persisted run remains visible. Verify that each tenant exposes only its authorized resources.

### Run fresh read-only examples

Simpsons prompt:

> Using the authorized tickets dataset, count complaint tickets grouped by their recorded status and prepare an evidence-backed report. Use all matching records without a date restriction. Do not perform external actions.

Subway prompt:

> Analyze purchase-order counts and total values by status and currency, and prepare an evidence-backed report. Do not perform external actions.

These are proposed acceptance prompts, not a claim that both exact prompts have already passed. Review the generated plan and use the normal save/run and approval flow. Check the chosen source, completed dependencies, evidence references, report limitations and numerical totals against the same source snapshot. Keep currency totals separate. Check that refreshing preserves the run and that no external action was introduced.

For failures, record the prompt, workflow/run ID, expected result, actual result and screenshot. Check browser Console/Network together with correlated backend logs; do not share credentials or an unredacted HAR export.

### Additional acceptance coverage

- Empty results, invalid input, unavailable sources and stale source bindings should give useful errors or clarification.
- Reject/expire approvals, cancel execution, retry failures and test restart recovery on staging or dedicated test resources. Verify that side effects are not duplicated.
- If testing schedules, inspect the intended timezone, next occurrence, source scope and approvals before activation. Use a near-term staging schedule to check actual firing and durable history.
- Record each scenario as PASS, FAIL or BLOCKED with evidence.

Authenticated browser automation, full frontend regression, load/soak testing and live external-write verification were not performed. Phase 3 subsequently added focused frontend tests, type checking, lint and production-build verification; those do not establish full browser acceptance.

## 9. Inspecting evidence and rerunning the focused check

Find the currently configured release and inspect its recorded version:

```bash
service=agentic-builder-simpsons.service
app="$(systemctl show "$service" --property=WorkingDirectory --value)"
release="$(dirname "$(dirname "$app")")"
cat "$app/runtime/release.json"
systemctl is-active "$service"
```

For the release layout documented here, rerun the focused unified execution tests:

```bash
cd "$app"
"$release/venv/bin/python" -m pytest -q tests/test_unified_execution.py --tb=short --disable-warnings
```

Inspect historical deployment evidence directly:

```bash
recorded_release=/home/raf/agentic-ai-builder/.local/unified-phase2-release-20261127T155305Z
python3 -m json.tool "$recorded_release/final-verification.json"
python3 -m json.tool "$recorded_release/saved-workflow-preservation.json"
python3 -m json.tool "$recorded_release/simpsons-live-workflow.json"
python3 -m json.tool "$recorded_release/subway-live-workflow.json"
```

Other evidence includes `manifest.json`, `deployment-result.json`, `read-only-smoke.json`, `state-preservation.json`, test logs and the `backups/` directory. These are local operational artifacts and can contain internal metadata; do not publish the entire release directory or private configuration snapshots.

## 10. Remaining work

The following work is still outstanding:

- Complete authenticated frontend acceptance for both tenants: login, workflow creation/save, Run, per-attempt traces, refresh persistence, reports, approvals, cancellation and tenant isolation.
- Test the user's existing email-capable Purchase Order Status Report through the browser. Phase 4 subsequently executed its query and report preparation through the normal API and retained a pending email approval; full browser acceptance and email delivery remain unverified.
- Verify actual production purchasing data. The independently checked Subway aggregation used the active immutable demonstration dataset, which is explicitly modeled data.
- Define and approve the population/field semantics for the Simpsons operating-hours calculation. The status-count check does not establish those semantics.
- Complete load/soak testing and provider-specific failure, reconciliation and external-write qualification on dedicated test resources.
- Verify delivery to an actual remote OpenTelemetry collector. Exporter diagnostics and durable local execution events do not prove remote receipt.
- Assess unsupported crash/recovery boundaries and explicitly blocked ambiguous writes. The implementation does not guarantee exactly-once behavior for every external provider.

The original seven Phase 2 failures are no longer listed as unresolved: the affected selections passed during Phase 3. Passing those selections does not establish that the entire repository test suite is green. The historical Phase 1–3 status is superseded by the Phase 4 evidence in sections 17–22; full acceptance remains qualified.

## 11. Phase 3: fault tolerance, recovery and observability

### Bounded provider execution

`runtime/execution_control.py` adds a process-level invocation capacity limit. The default is 32 concurrent invocations, configurable through `BUILDER_INVOCATION_CONCURRENCY` from 1 to 256. It rejects excess work rather than building an unbounded waiting queue.

If the caller times out or cancels while an underlying synchronous provider call continues, the occupied slot remains held until that call actually settles. This prevents repeated timeouts from creating unlimited background calls. Diagnostics report capacity, in-flight calls, rejections and outstanding calls after caller exit. They explicitly identify process scope and lack of remote termination support. An uncooperative synchronous call cannot safely be killed by the Python timeout mechanism.

### Retry policy and durable recovery

`runtime/retry_policy.py` centralizes retry classification and delay calculation. It uses a bounded exponential delay with jitter, trusted transient error codes and explicit retry-safe/read behavior. External writes are excluded from automatic retry under this policy.

`runtime/graph.py` records the failed attempt, persists its future `available_at` time, and uses a distinct invocation for the next attempt while retaining the operation identity and frozen inputs. Worker claims and lease renewal are logged. Existing search-recovery guards in deployed variants were preserved and integrated with the common delay calculation and attempt boundary.

Configuration:

| Variable | Recorded behavior |
| --- | --- |
| `BUILDER_INVOCATION_CONCURRENCY` | Default 32; accepted range 1–256; process-local capacity. |
| `BUILDER_RETRY_BASE_SECONDS` | Default 1 second. |
| `BUILDER_RETRY_MAX_SECONDS` | Default 60 seconds; maximum 3,600 seconds. |

Excessive provider retry guidance produces a typed failure instead of retrying earlier than the provider permits. Recovery retains existing ownership, approval, cancellation, action-receipt and source-pin checks. Ambiguous writes remain blocked for reconciliation; arbitrary model context is not automatically replayed across unsupported crash boundaries.

### Execution timing, events and diagnostics

`runtime/executors.py` records measured execution start, end and duration in result lineage. `runtime/service.py` retains this timing and the step, invocation, parent, attempt, operation and reference metadata in durable records. Run terminal timing uses the actual run interval. Ownership rejection is logged.

Authenticated worker-health diagnostics now include process invocation capacity and scoped execution diagnostics such as run states, stale leases, effects, retry events, telemetry backlog and actual persistence engine. The production application stores used in these releases are SQLite. PostgreSQL verification used a disposable test cluster; it was not a production migration.

`runtime/observability.py` exports spans only when real start/end timing exists. It preserves available parent/upstream relationships using a bounded context cache. It does not fabricate zero-duration spans for every instantaneous event or promise complete parent linkage after every restart.

The exporter records confirmed batch success/failure using bounded buffering and timeouts. Recorded SDK settings include a 2,048-item queue, batches of 128 and a five-second timeout. A buffered event is not proof that a remote collector received it. Durable database events remain the execution audit authority.

### Frontend attempt traces and deployment dependency

| File | Resulting behavior |
| --- | --- |
| `frontend/src/features/builder/trace-attempts.ts` | Groups trace records by exact invocation, keeping legacy unattributed records separate. |
| `frontend/src/features/builder/NodeTrace.tsx` | Displays each attempt's own input/output/error/timing, preserves failed attempts, and distinguishes graph transitions from data handoffs. |
| `frontend/src/features/builder/useWorkflowTrace.ts` | Avoids leaving steps running after the owning run becomes terminal. |
| `frontend/src/domain/types.ts` | Includes cancelled step status. |
| `frontend/src/features/builder/NodeTrace.test.tsx` | Covers the changed attempt presentation. |

Partial and uncertain outcomes remain visibly qualified. Phase 3 also upgraded the deployed frontend's Next.js dependency from 16.4.3 to 16.4.6 after the build security gate rejected the earlier version. The production build subsequently passed; the gate was not bypassed. The frontend has its own release dependencies and build artifacts.

### The seven earlier failures

All five procurement tests passed after correcting their mocked asynchronous execution setup to advance the queued ingestion stage before checking downstream review/send behavior. Their safety assertions remained in place; the tests did not send live procurement emails.

The spreadsheet-intent test was updated to use the actual capability contracts rather than an incomplete legacy fixture. The Simpsons paraphrase expectation was corrected for punctuation while retaining independent checks that public synthesis is excluded from internal scope. These corrections establish passing regression checks, not new proof of live provider delivery.

### Phase 3 automated checks

These selections overlap. Counts and warnings are copied from recorded evidence.

| Selection | Recorded result |
| --- | --- |
| Seven previously failing regressions | 7 passed; 58 warnings. |
| Root focused reliability selection | 78 passed; 11 warnings. |
| Simpsons candidate reliability selection | 78 passed; 11 warnings. |
| Subway candidate reliability selection | 77 passed; 11 warnings. |
| Initial shared candidate selection | 74 passed; 3 failed because of stale worker fixtures. |
| Final restart/concurrency selection, each of shared, Simpsons and Subway | 24 passed; 2 warnings per candidate after fixture correction. |
| Final retry selection | 18 passed; 2 warnings. |
| Disposable PostgreSQL checks | 6 passed; 2 warnings. |
| Schedule/recovery checks | 6 passed; 2 warnings. |
| Focused frontend tests | 6 passed. |
| Frontend type checking, focused lint, production build | Passed. |
| Contract validation and whitespace checks | Passed. |

The initial shared selection was not rerun as the identical full selection after the fixture correction; the affected restart/concurrency checks were rerun successfully. The report retains that distinction.

Schedule tests covered restart handling, stale ownership, concurrent due work, completed-send replay protection, uncertain Gmail effects blocking overlap, subscription cancellation and isolation. They used controlled test resources; they do not certify all live schedule/provider combinations.

### Phase 3 deployment and preservation

Release directory: `.local/reliability-phase3-release-20261127T163145Z/`.

Release ID: `reliability-phase3-release-20261127T163145Z-5c760fa3805d`.

Recorded activation: **27 November 2026, 16:43:22 UTC**. Shared API, shared worker, Simpsons, Subway and frontend were active at deployment verification. Frontend build ID: `i4Y10n2RlumNrZ5fGqr5k`.

The rollout used isolated application copies and consistent backups of ten SQLite databases, with private service configuration snapshots. It verified original workflow revisions, tenant/source bindings, action-effect rows and schedule configurations against the backups. Recorded original revision counts were 85,189 shared, 114 Simpsons and 112 Subway; original schedule counts were 0, 10 and 22 respectively. These are historical preservation counts, not current totals.

No DDL migration was introduced. Source hashes matched the release manifests. No new Git commit or remote publication was created as part of these deployments. Subway subsequently moved to the two inherited fix releases described below; shared, Simpsons and frontend retained the Phase 3 release.

## 12. Phase 3 live read-only verification

| Tenant | Workflow ID | Run ID | Recorded result |
| --- | --- | --- | --- |
| Simpsons | `cw_6d48a63b66d5fe144af20abf` | `run_3094818f6d634499994807c8448f3f52` | Completed. |
| Subway | `cw_0e5585e08b4dff0086ea8c0e` | `run_3b4196d3083845b19c110a94981d3591` | Completed. |

Each run retained four execution attempts/contracts with timed results and three output references. Each had zero external action-effect records. Correlated logs were checked using:

```text
Simpsons: phase3_verify_simpsons_20261127T164549
Subway:   phase3_verify_subway_20261127T164551
```

Subway purchase-order aggregation was independently compared with all eight source purchase orders across five status/currency groups. Counts and sums matched. The query used no date restriction and returned all five result groups without further pages.

The checked source was **`subway-demonstration-v1`**, an explicitly modeled demonstration dataset. Its source SHA-256 was `e29d250b172a64701e3af577a8fa4c5db77d5662e68f3c1ddfd1bfeda128f80c`. This proves agreement against that immutable demonstration snapshot, not current production purchasing activity or official Subway policy.

Authenticated direct API checks and served frontend-build checks passed. Authenticated public browser acceptance was not performed. The initial verification-script routing errors were corrected and successful final checks retained; initial attempt artifacts were preserved rather than presented as successful runs.

## 13. Deployed fix: SQLite workflow database contention

### Reported issue and diagnosis

The Purchase Order Status Report displayed `API_DATABASE_BUSY` with an unknown command outcome. Reported request/correlation ID: `c20006f6-5b68-4bb0-9264-dd2a789636f4`.

The failed request waited approximately three seconds before returning 503. The idle expiry worker was taking write transactions, contributing to contention with API writes. Inspection found no runtime run created for the failed request or the affected workflow at that verification point.

### Implementation

| File | Change |
| --- | --- |
| `workflow_api/storage.py` | Adds FIFO writer admission shared by store instances for the same resolved SQLite path in one process. Waiting consumes the transaction's existing timeout budget; transaction bodies are not replayed automatically. Readers do not acquire this writer gate. |
| `runtime/service.py` | Expiry performs a read-only candidate scan first, then rereads and updates only actually expired runs under a write transaction. Concurrent cancellation is preserved. |
| `runtime/worker.py` | Non-fair polling filters out leases and deferred work that are not due before attempting execution. |
| `tests/test_sqlite_writer_contention.py` | Covers writer ordering, readers, external lock timeouts, timed-out queue cleanup, idle expiry and cancellation between scan/update. |

The admission gate is process-local. SQLite remains responsible for cross-process locking, and external lock contention can still return a bounded typed error. This fix does not claim to eliminate every possible database-busy response or migrate production to PostgreSQL.

### Deployment and verification

Release: `.local/sqlite-writer-fix-20261127T171208Z/`.

Release ID: `sqlite-writer-fix-20261127T171208Z-d5eb6c07b544`.

Activated on Subway only at **17:13:26 UTC**. The isolated release inherited the deployed Phase 3 tenant code. Other service PIDs and the frontend were unchanged. A consistent Subway database backup and private service snapshot were retained; original revisions, tenant/source bindings and existing effect rows were preserved.

Focused checks passed on the working tree and actual Subway candidate: **81 passed; 15 warnings**. Separate disposable PostgreSQL checks passed: **6 passed; 2 warnings**.

The affected saved workflow loaded and compiled through the normal APIs. Eight concurrent reads completed successfully. At the recorded check, workflow read took approximately 149 ms and compilation 351 ms; these are observations, not load-test benchmarks. No workflow execution or email was performed during verification.

## 14. Deployed fix: stale capability assignment and failed-check recovery

### Reported issue and diagnosis

The same Purchase Order Status Report subsequently displayed `WORKFLOW_READINESS_FAILED`, with `STALE_ASSIGNMENT` for `subway_query`.

| Field | Recorded value |
| --- | --- |
| Workflow | `cw_01c68b78a90201a753ed7b25`, revision 1. |
| Composition | `composition_01c68b78a90201a753ed7b25`. |
| Query agent | `ca_2b598b568417c49b2e979590`. |
| Request/correlation | `1945922f-aac5-4534-951c-b3ee2de016bd`. |

Normal workflow inspection and compilation reproduced the problem: the adapter retained a cached grant after the registered agent revision changed. Revalidation returned `STALE_ASSIGNMENT`, but subsequent reviews kept retrying the same cached grant. The saved workflow also retained a failed readiness report with that blocking issue. Email independently remained pending approval.

### Implementation

`workflow_api/registry_adapter.py` now removes a stale cached grant and requests a new assignment through `RegistryService.assign`. Current subject/workspace, agent, tool, schemas, permissions, scopes, policy, destination and approval checks still apply. It does not copy approval evidence from an old binding or grant authority from browser/model input. Non-authorized cached entries are removed rather than retained as executable grants.

`workflow_api/run_entry.py` now allows a later explicit Run to perform full validation again when a validated revision has a saved failed readiness report. The normal validator, including semantic review where applicable, must succeed. Approved/published revisions and explicit human review/action gates retain their existing handling. This avoids permanently trapping an otherwise repaired workflow behind an earlier setup failure.

Regression tests were added in `tests/test_registry_assignment_refresh.py` and `tests/test_run_entry.py`. Existing adapter expectations were updated to assert the new behavior: an eligible current policy can issue a fresh grant, while a disabled tool still returns `TOOL_UNAVAILABLE`. Direct Registry revalidation continues to reject stale references.

### Tests and deployment

| Selection | Recorded result |
| --- | --- |
| Working-tree Registry/API/worker-authorization selection | 53 passed; 298 warnings; 16 subtests passed. |
| Actual Subway candidate Registry/API/composition/action-approval selection | 95 passed; 378 warnings; 16 subtests passed. |
| Working-tree Run/readiness selection | 68 passed; 18 warnings. |
| Actual Subway candidate Run/readiness selection | 68 passed; 18 warnings. |
| Contracts, Python syntax and scoped whitespace checks | Passed. |

Tests cover fresh binding after agent re-registration, disabled tools, incompatible schemas, missing scopes, revoked provider authority and new approval requirements. Run tests verify that repaired setup is rechecked without automatically approving or executing it. Counts overlap and are not a unique-test total.

Release: `.local/registry-refresh-fix-20261127T173034Z/`.

Release ID: `registry-refresh-fix-20261127T173034Z-a2cf5d1db0b7`.

Activated on Subway only at **17:35:02 UTC**. It inherits the SQLite contention fix and all prior deployed tenant changes. Only two application files changed in this release: the Registry adapter and Run entry handler. No frontend rebuild or database schema migration was required.

Post-deployment checks verified source hashes, service readiness and unchanged `revisions`, `client_isolation` and `client_source_bindings` tables against the consistent preactivation backup. Other service PIDs were unchanged.

For the exact saved workflow, `subway_query` was authorized both before and after normal compilation; the registered agent advanced from version 1 to 2 without becoming trapped behind a stale grant. The email tool remained `pending_approval` with `approval_required: true`. The overall Registry review therefore was not reported as fully authorized; pending email approval remained visible. Runtime readiness distinguishes that expected approval state from a blocking missing capability.

No run was started and no email was sent during this verification. The saved failed report was deliberately not edited directly; the user's next explicit Run uses the tested full revalidation path. The complete browser Run-to-email scenario remains unverified.

## 15. Pre-Phase-4 deployment and rollback references (historical)

These are recorded deployment results, not a new uptime check performed while writing this document.

| Service | Latest recorded application release | Recorded state |
| --- | --- | --- |
| `agentic-builder-backend.service` | `reliability-phase3-release-20261127T163145Z/shared/app` | Active at recorded verification. |
| `agentic-builder-worker.service` | `reliability-phase3-release-20261127T163145Z/shared/app` | Active at recorded verification. |
| `agentic-builder-simpsons.service` | `reliability-phase3-release-20261127T163145Z/simpsons/app` | Active at recorded verification. |
| `agentic-builder-subway.service` | `registry-refresh-fix-20261127T173034Z/subway/app` | Active after latest fix verification. |
| `agentic-builder-frontend.service` | `reliability-phase3-release-20261127T163145Z/frontend` | Active at recorded verification; unaffected by subsequent Subway fixes. |

All release paths above are relative to `/home/raf/agentic-ai-builder/.local/`. Existing nginx and Subway Mongo services were retained. The Python fix releases reuse the locked Phase 1 environment; Phase 3 frontend dependencies are separate.

Recorded systemd overrides, newest first for Subway:

1. `~~~~~~registry-refresh-fix.conf`: removing only this override and restarting Subway selects the prior SQLite writer-fix release.
2. `~~~~~sqlite-writer-fix.conf`: removing this too selects Subway's Phase 3 configuration.
3. `~~~~reliability-phase3.conf`: the Phase 3 override applies to all five listed services; removing it after any newer service-specific override selects the preceding configuration for that service.
4. `~~~unified-phase2-final.conf` and `~~unified-phase2.conf`: historical Phase 2 layers below Phase 3.

These are rollback references, not executed rollback commands. Inspect actual current service configuration before acting. Reload systemd after changing an override and restart only the intended services. Preserve current databases: restoring an older backup can erase newer legitimate activity and is not a routine code rollback.

## 16. Testing, logs and evidence after the Registry fix (historical)

### Frontend check for the reported workflow

1. Sign in normally at <https://praxi.bellcorpstudio.com/login> using the Subway account.
2. Fully reload the page and reopen Purchase Order Status Report.
3. Click Run once. The normal Run path should recheck the previously failed readiness report.
4. Confirm the stale query-assignment error is absent. Inspect source scope, run timeline and any report produced.
5. If email approval appears, review the exact recipient and message before approving it. A pending email approval is expected; successful live email delivery was not established by the repair verification.
6. Refresh and confirm the same persisted run/history remains visible. If a new failure occurs, retain its request/correlation and run IDs and inspect correlated logs.

See section 8 for additional tenant, error, approval and schedule acceptance scenarios. Deliberate restart, fault injection and external-write tests should use dedicated test resources.

### Inspect current logs

The command below discovers the configured application and PID rather than assuming an older release directory:

```bash
service=agentic-builder-subway.service
app="$(systemctl show "$service" --property=WorkingDirectory --value)"
pid="$(systemctl show "$service" --property=MainPID --value)"
tail -n 100 -F "$app/.local/logs/builder-$pid.txt"
```

If `BUILDER_LOG_DIR` overrides the default directory, use that configured path. Recompute the PID after restarts. Press Ctrl+C to stop following. For service startup errors, also use:

```bash
journalctl -u agentic-builder-subway.service -n 100 --no-pager
```

Operational log fields, rotation settings and payload sanitization are described in sections 2 and 7. Raw datasets, secrets and complete provider payloads are not dumped into these logs.

### Rerun the latest focused checks

These tests use disposable test resources rather than executing the saved email workflow:

```bash
service=agentic-builder-subway.service
app="$(systemctl show "$service" --property=WorkingDirectory --value)"
release="$(dirname "$(dirname "$app")")"
cd "$app"
"$release/venv/bin/python" -m pytest -q tests/test_registry_assignment_refresh.py tests/test_run_entry.py tests/test_workflow_readiness.py --tb=short --disable-warnings
```

The command above is a suggested focused rerun, not a claim that this exact combined selection was run while writing the report. Recorded selections and their actual counts appear in sections 11, 13 and 14.

### Evidence index

| Release directory under `.local/` | Evidence to inspect |
| --- | --- |
| `foundation-phase1-release-20261127T144943Z` | Final shared/Simpsons/Subway test logs and Phase 1 deployment evidence. |
| `unified-phase2-release-20261127T155305Z` | `final-verification.json`, `saved-workflow-preservation.json`, live-workflow JSON, test logs and backups. |
| `reliability-phase3-release-20261127T163145Z` | `final-verification.json`, `deployment-result.json`, `state-preservation.json`, `public-build-verification.json`, `simpsons-phase3-live.json`, `subway-phase3-live.json`, `subway-source-baseline.json`, test/build logs and backups. |
| `sqlite-writer-fix-20261127T171208Z` | `final-verification.json`, `live-verification.json`, `manifest.json`, `deployment-result.json`, `candidate-tests.log`, `postgres-tests.log` and backup. |
| `registry-refresh-fix-20261127T173034Z` | `final-verification.json`, `manifest.json`, `deployment-result.json`, `candidate-tests.log`, `run-tests.log`, `contracts.log`, `deploy.log` and backup. |

These artifacts contain operational/internal metadata. Do not publish private configuration snapshots or entire backup/release directories. This report records completed work and explicit limits; writing it did not redeploy services, run workflows, send email or change application behavior.


## 17. Phase 4 delivery status and architecture

**ALL FOUR PHASES IMPLEMENTED AND DEPLOYED WITH OUTSTANDING ACCEPTANCE LIMITATIONS.** Implementation, deployment and acceptance are separate results. This status retains the limits below and does not certify every roadmap/provider/browser combination.

Deployment time: **2026-11-27T19:06:30.754516+00:00**, UTC. Release: `stabilization-phase4-release-20261127T175803Z-288152c5a368`. Source commit: `288152c5a368bdcef572a5ce1c5ab15bbdbe6a07`. Published branch: `stabilization/phase4-20261127` at [the configured repository](https://github.com/Aravindbellcorp/Praxi-Agentic-AI-Builder/tree/stabilization/phase4-20261127). Later documentation commits do not change this deployed source identity.

Six business/model implementations moved from `runtime` into existing `workflow_api` ownership: execution actions, capability composition, model adapters, aggregate math, Subway query modeling and percentages. Small compatibility facades remain at the prior imports. The four core execution modules no longer directly import API modules or HTTP frameworks. A fixed server-defined `RuntimeBindings` allowlist connects application preparation/verification to the runtime. Workflows and model output cannot install callbacks. Registry operation semantics and shared execution policy context have independent owners.

The existing Registry, compiler, CrewAI/model adapters, invocation executors, worker, receipts and persistence still execute work. Specialized source/configuration discovery, trigger polling, case-evidence reads and authoring APIs retain their established scoped paths. Static public graph helpers retain compatibility action imports; planner authoring and legacy helpers retain intentional application dependencies. No wholesale scheduler/framework replacement or elimination of every reverse dependency is claimed. See [stabilization-architecture.md](stabilization-architecture.md) for ownership and limitations.

Frozen inputs/digests, exact approvals, authority rechecks, state versions, terminal guards, action receipts, bounded retries/capacity, measured timing and durable attempt events remain in the candidates. SQLite writer admission and Registry stale-grant refresh are retained. The shared backend preserves its older approved-revision lifecycle; the tenant Run handlers retain failed-readiness revalidation.

The shared gate exposed a missing `calendar_intent` module already required by the baseline frozen-action checker. Restoring the existing validator repaired six schedule failures without bypassing calendar validation. The original failing selection remains in `shared-final-source-gates-before-calendar-repair`.

## 18. Source control, reproduction and quality gates

The previous phase changes were committed together with Phase 4, followed by reviewed release-integrity corrections. The source manifest binds the exact commit, each backend variant and the frontend. Compatibility overlays in `deployment/variants/` preserve existing deployed business differences; they are source patches, not credentials or tenant database snapshots. All four variants were exported from commit `288152c5a368bdcef572a5ce1c5ab15bbdbe6a07` and their managed hashes verified against the versioned index (`reproduction-activation-*.log`). Eliminating historical variant drift remains maintenance work.

Private configuration, database backups and runtime state remain outside publication. The source audit and secret-pattern checks found no matching credential material in the selected publication; this is a scoped check, not proof that every historical artifact is harmless. Existing OpenSpec files were preserved separately and not used for Phase 4. Python 3.12 constraints, Node 22.23.4 and the npm lockfile define the verified toolchain. Python constraints are platform-specific pins, not wheel hashes.

Permanent backend gates require architecture, versioned contracts, dependency/lock checks, execution/authorization/reliability/persistence/reference tests and disposable PostgreSQL checks. Activation rejects missing, failed, stale or wrong-variant receipts and changed source/build hashes. A deliberate forbidden import in an isolated fixture fails the gate; removing it passes. Tests also reject fabricated incomplete receipts and detect source tampering below a private `.local` release path.

The frontend gate requires focused trace/Stop tests, type checking, lint and production build. The final clean receipt is `frontend-gates-activation/gate.json`; every command was rerun with the corrected source-manifest exclusions. An earlier receipt that incorrectly included generated cache logs is retained as historical evidence rather than used for activation.

GitHub Actions was explicitly approved by the user and published using checkout, setup-python, setup-node and upload-artifact. The [hosted run for the deployed source commit](https://github.com/Aravindbellcorp/Praxi-Agentic-AI-Builder/actions/runs/46052490805) completed successfully. Actual status is recorded in `hosted-ci-final.json`; configuration alone is not treated as a passing hosted run.

| Backend candidate | Final focused backend selection | Disposable PostgreSQL selection |
| --- | --- | --- |
| shared | 73 passed, 223 warnings in 514.39s (0:08:34) | 6 passed, 2 warnings in 8.51s |
| simpsons | 74 passed, 223 warnings in 529.32s (0:08:49) | 6 passed, 2 warnings in 7.27s |
| subway | 73 passed, 223 warnings in 368.89s (0:06:08) | 6 passed, 2 warnings in 9.18s |

Selections overlap and must not be summed. Shared/Subway explicitly omit the Simpsons-only paraphrase test because those preserved variants do not own its planning module; Simpsons and canonical hosted CI include it. Final frontend checks: six tests passed, type checking passed, focused lint passed and production build passed. This is not a full repository test-suite or authenticated browser claim. Earlier interrupted/superseded gate runs are not passing evidence.

The reference regression uses actual ontology/compiler/Registry/CrewAI/runtime paths with mocked model and provider transports. It checks registered capability selection, exact source record IDs, downstream evidence/report consistency, typed agent/tool records and zero external effects. Persistence checks include bounded cross-process SQLite writer contention without transaction replay and a disposable backup/restore integrity check. Schedule checks cover restart recovery, stale ownership, concurrent occurrence deduplication, confirmed-send replay protection, uncertain effects and cancellation/isolation.

Controlled disposable concurrency completed four independent read workflows in 1,246.478 ms with peak two model calls. Reload preserved all four completed states. A hanging provider timed out to its caller in 20.124 ms but retained its occupied capacity until the underlying call settled; excess work was rejected. These mocked-provider measurements are not production load/soak or scalability qualification.

Outstanding dependency findings after the compatible Vite patch: **one high and nine moderate**, recorded by the final npm audit. The remaining high Zod finding requires a reviewed major-version migration across existing APIs. Zero-vulnerability status is not claimed.

## 19. Deployment, data preservation and rollback

All five services were activated from the verified isolated release: shared API, shared worker, Simpsons, Subway and frontend. Frontend build ID: `v3nNgW9PL4iJuKVmcvV6q`. Nginx and Mongo were retained. No DDL migration or production PostgreSQL migration occurred. Production persistence diagnostics report SQLite; PostgreSQL checks used a disposable cluster.

Activation waited for a safe work boundary, stopped the affected services, created ten consistent SQLite backups with integrity checks and private service snapshots, then installed `~~~~~~~stabilization-phase4.conf`. Authenticated readiness and active service checks passed. `state-preservation.json` compares original revisions, isolation/source bindings, action effects and schedule configurations against the preactivation backups. The original workflow revision counts were 85,189 shared, 115 Simpsons and 118 Subway; schedule counts were 0, 10 and 22. This comparison precedes new acceptance workflows; those subsequently add legitimate revisions/runs. Worker leases/heartbeats, Subway workspace settings and schedule polling records changed during normal startup; original schedule configurations remained equal.

The activation manifest, `deployment-result.json`, `database-backups.json`, `state-preservation.json` and `final-verification.json` are private release evidence under `/home/raf/agentic-ai-builder/.local/stabilization-phase4-release-20261127T175803Z`. Operational logs retain private permissions and sanitize payloads. They do not dump all raw datasets or automatically trace every function.

For code rollback, inspect current drop-ins first. Removing only the Phase 4 drop-in from the five affected services, reloading systemd and restarting those services selects their preceding release (Subway's Registry fix; Phase 3 for the others). Preserve current databases. Do not restore old backups over newer legitimate activity as routine code rollback. The first activation failed readiness because launcher/configuration data roots disagreed. Automatic rollback restored prior overrides without restoring old databases. The operator-root fix was then probed under the actual configurations and all backend gates rerun before successful deployment. Evidence from the real failed activation is retained in `failed-activation-1/`; it was not a deliberate production fault injection.

## 20. Phase 4 live acceptance actually performed

| Tenant | Workflow | Run | Outcome |
| --- | --- | --- | --- |
| Simpsons | `cw_42e90c66ef684a76e2afaf1e` | `run_dee16db88a814b61b864ba0c2f2770be` | `completed` |
| Subway | `cw_a27e8df7716e0ca4160fc493` | `run_930d06b92d3143c2982ab55f57668380` | `completed` |

Actual Simpsons prompt: Count engine complaint tickets by recorded status and prepare an evidence-backed report. Do not perform external actions.

Actual Subway prompt: Summarize purchase-order counts and total values by status and currency. Include all matching authorized records and prepare an evidence-backed report. Do not perform external actions.

Correlation IDs: `phase4_verify_simpsons_20261127T190757` and `phase4_verify_subway_20261127T190758`. Their private live JSON records retain selected source/ontology context, attempt contracts, timing, output/evidence references, independent comparisons and actual errors where applicable. Sanitized correlated log samples are retained separately. Both verification workflows disallow external writes and had zero external effect records.

Simpsons independent comparison: 5810 records, 3 groups, metadata revision 16, matched=True. A mutable source comparison is an independent read near execution time, not a shared atomic snapshot.

Subway independent comparison: Dataset subway-demonstration-v1, SHA-256 e29d250b172a64701e3af577a8fa4c5db77d5662e68f3c1ddfd1bfeda128f80c; 8 source records, 5 groups, matched=True. This was the immutable modeled demonstration dataset, not production purchasing activity. The query scanned all eight records, returned all five groups and had no remaining pages.

Existing Purchase Order Status Report (`cw_01c68b78a90201a753ed7b25`): recorded status `paused_for_approval`, run `run_ea4c047cb4f74bc49a2cc96243490420`. The query and email-content preparation completed; `send_purchase_order_report_email` remained `waiting_for_approval`, with zero external effect records. Verification used normal compilation/Run paths and did not submit email approval. See `existing-purchase-order-verification.json` for exact readiness, completed outputs, pending approvals or blocking details. A waiting email approval is not successful delivery.

Public frontend accessibility, authenticated direct APIs, current worker heartbeats, adapter readiness and tenant authentication rejection were checked. Authorized tenant assertions used the existing server transport; no browser login was bypassed. Authenticated public browser acceptance remains outstanding.

## 21. Manager acceptance instructions

Open https://praxi.bellcorpstudio.com/login and sign in normally. Use separate browser profiles for tenants. The following are manual acceptance instructions, not a claim they were all executed.

**A — Simpsons:** In Overview enter: “Count engine complaints grouped by recorded status and prepare an evidence-backed report. Include all matching authorized records. Do not perform external actions.” Review source and plan, save and Run once; verify counts, coverage, evidence and actual trace status. Operating-hours acceptance remains blocked on approved population/field semantics.

**B — Subway:** Enter: “Analyze purchase-order counts and total values by status and currency using all authorized records. Prepare an evidence-backed report without performing external actions.” Keep currency totals separate and inspect source freshness/coverage; modeled demonstration data cannot establish production purchasing activity.

**C — Existing workflow:** Open Purchase Order Status Report. Inspect existing active/pending runs before clicking Run once. Confirm no stale assignment, normal readiness checks, completed reads/report and visible email approval. Do not approve an unwanted email for testing.

**D — Trace:** Open a completed run and each step/attempt. Inspect its own inputs, outputs, duration, error and evidence references. Refresh; persisted information should agree.

**E — Isolation:** Sign in separately to Simpsons and Subway. Check their own Knowledge Map, ontologies, authorized datasets and workflow history. No foreign tenant evidence should be visible.

**F — Schedule:** On dedicated test resources create a near-term schedule with an explicit timezone. Verify actual firing, durable history, retries and cancellation. Preserve existing schedules; remove only temporary test automation.

**G — Cancellation:** Start an authorized multi-step read workflow and use Stop while active. Verify no new work starts, completed evidence remains, cancellation persists after refresh, and late responses cannot advance the run. Inject provider failures/restarts only on dedicated test resources.

Record PASS/FAIL/BLOCKED, prompt, workflow/run/correlation IDs and expected versus actual results. Browser Console/Network and correlated backend logs help diagnose failures; do not publish credentials or unredacted network exports.

## 22. Operational commands and remaining qualification

Discover the active application rather than assuming an old path:

```bash
systemctl is-active agentic-builder-backend.service agentic-builder-worker.service agentic-builder-simpsons.service agentic-builder-subway.service agentic-builder-frontend.service
service=agentic-builder-subway.service
app="$(systemctl show "$service" --property=WorkingDirectory --value)"
pid="$(systemctl show "$service" --property=MainPID --value)"
release="$(dirname "$(dirname "$app")")"
cat "$app/runtime/release.json"
tail -n 100 -F "$app/.local/logs/builder-$pid.txt"
journalctl -u "$service" -n 100 --no-pager
```

Use the configured `BUILDER_LOG_DIR` if overridden. Recompute PID after restart. Filter a known run/correlation identifier using `rg -F 'ACTUAL_ID' "$app/.local/logs"`. Durable attempts are in `runtime_runs.document.execution_contracts`, scoped by workspace and run ID; normal authenticated `GET /runs/{run_id}`, `/runs/{run_id}/events` and `/worker-health` expose execution/health information. Worker health includes actual persistence and process capacity; local buffering is not proof of remote telemetry receipt.

Actual gate commands executed from each candidate app used its isolated project root and disposable test DSN:

```bash
cd "$app"
BUILDER_PROJECT_ROOT="$app" BUILDER_TEST_POSTGRES_DSN="$test_dsn" "$release/venv/bin/python" -m scripts.release_gate --variant subway --postgres --evidence "$release/subway-final-source-gates"
"$release/venv/bin/python" -m scripts.check_architecture --root "$app"
PATH=/home/raf/.nvm/versions/node/v22.23.4/bin:$PATH "$release/venv/bin/python" -m scripts.frontend_release_gate --root "$release" --evidence "$release/frontend-gates-activation"
```

The disposable cluster was stopped after checks; set up a new isolated DSN before rerunning PostgreSQL tests. Never substitute production credentials. Detailed actual subprocess commands and exit codes are in each gate JSON. Source export uses `python -m scripts.release_artifacts --repository /home/raf/agentic-ai-builder --revision 288152c5a368bdcef572a5ce1c5ab15bbdbe6a07 --variant subway --destination NEW_EMPTY_DIRECTORY --gate "$release/subway-final-source-gates/gate.json"`.

`python -m scripts.activate_release --manifest "$release/manifest.json"` is a **preactivation** integrity check; after activation it intentionally rejects because the expected previous WorkingDirectory has changed. Postactivation source/build/metadata verification is recorded in `final-verification.json`. Review current drop-ins with `systemctl cat "$service"` before a rollback.

Remaining qualification: authenticated browser coverage; full load/soak and provider-specific external-write/reconciliation testing; remote OpenTelemetry receipt; real production Subway purchasing data; approved Simpsons operating-hours definitions; complete historical variant convergence; and the outstanding dependency findings. No unconditional exactly-once, unrestricted production readiness or full-roadmap acceptance is claimed.


### Inspect persisted attempt identities and timing

Use the recorded tenant run below, or substitute an authorized run from that tenant:

```bash
"$release/venv/bin/python" - <<'PYCODE'
from pathlib import Path
import json, sqlite3
path = Path('/home/raf/agentic-ai-builder/.local/tenants/subway/workflows.sqlite3')
with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as db:
    row = db.execute('SELECT document FROM runtime_runs WHERE workspace=? AND run_id=?',
                     ('client-subway', 'run_930d06b92d3143c2982ab55f57668380')).fetchone()
    run = json.loads(row[0])
    for invocation, record in run['execution_contracts'].items():
        request, result = record['request'], record.get('result', {})
        print(invocation, request['kind'], request.get('attempt'), result.get('status'),
              result.get('source_lineage', {}).get('execution_timing'))
PYCODE
```

### Verify current managed source against the deployment manifest

```bash
cd /home/raf/agentic-ai-builder
"$release/venv/bin/python" - "$release/manifest.json" <<'PYCODE'
import json, sys
from pathlib import Path
from scripts.release_artifacts import hashes
manifest = json.loads(Path(sys.argv[1]).read_text())
for backend in manifest['backends']:
    assert hashes(Path(backend['directory'])) == backend['source_hashes']
    print(backend['variant'], 'source hashes match')
PYCODE
```

### Code rollback commands

Inspect `systemctl cat` for each service before using these commands. They remove only this release's overrides and retain current databases. These commands were documented, not executed as a final rollback:

```bash
for unit in agentic-builder-backend.service agentic-builder-worker.service agentic-builder-simpsons.service agentic-builder-subway.service agentic-builder-frontend.service; do
  sudo rm -- "/etc/systemd/system/$unit.d/~~~~~~~stabilization-phase4.conf"
done
sudo systemctl daemon-reload
sudo systemctl restart agentic-builder-backend.service agentic-builder-worker.service agentic-builder-simpsons.service agentic-builder-subway.service agentic-builder-frontend.service
```

Saved workflows with stale source pins still require an explicitly reviewed replan/new revision through Overview. Source-pin rejection is not bypassed by the Registry assignment refresh. The Simpsons operating-hours meanings remain unresolved; recorded hour-meter and hours-covered fields must not be silently treated as equivalent approved business measures.


## 23. Public search availability and failure presentation fix

The Purchasing Exceptions Briefing failed at public web research, before downstream content preparation or delivery. Workflow `cw_ddb48a1007e0bbcd7bc9281b`, revision 1; original run `run_3646c1c3e2dd402fb351d8fc5fa75dc2`; correlation `7a05162f-0a7f-489a-96fd-de82b7509c47`. Its bounded search diagnostics recorded a primary RSS timeout and fallback backend failures. The deployed Python environment could not import `ddgs`: the SDK was listed only in the optional integrations profile and had not been included in the deployed runtime environment. The original run and its exhausted retry history were retained.

The runtime dependency profile now includes public research, with `ddgs`, `primp` and `lxml` pinned through the existing constraints. The release uses an independent Python environment; installation did not modify the preceding release's environment. Local adapter diagnostics and Run readiness reject missing search dependencies before dispatch. The subprocess also reports missing dependencies separately from a transient provider outage. Existing registered authority, approved limits, subprocess cancellation, backend deadlines and bounded read retry controls remain in force. No automatic external-write retry was introduced.

The workflow banner now describes the actual failed stage instead of inferring a delivery failure from the goal. The task inspector groups repeated identical failures while retaining individual durable attempts, and labels completion criteria as required checks rather than passed checks. Technical error details remain available.

Mandatory variant checks exposed two additional inherited differences: the shared runtime lacked current search diagnostics and adaptive read recovery controls, and Simpsons filtered out current backend names. Narrow reconciliations restored those controls while preserving variant lifecycle and business behavior. Two tenant planner-fixture tests are explicitly skipped in the shared variant because it does not contain their source-free planner fixture; runtime search tests still run. No source dataset, business query, approval or approved retry budget was hardcoded or expanded.

Activated **2026-11-27T20:18:14.991613+00:00**, UTC: release `public-search-fix-20261127T194624Z-18603f65e0d4`, source commit `18603f65e0d4254431e307fb0fd380edc2e8792e`, published on `stabilization/public-search-fix-20261127`. All five services passed authenticated readiness. Frontend build ID: `1xsPeHsgtjW_U0skrdnwI`. Ten consistent SQLite backups passed integrity checks; original revisions, tenant/source bindings, action-effect rows and schedule configurations matched the backups before new acceptance work. The served frontend assets matched the candidate, current worker heartbeats were active and all three backends reported the search adapter ready.

| Final release selection | Actual result |
| --- | --- |
| Shared backend | 121 passed, 2 skipped, 223 warnings; 512.64 seconds. |
| Simpsons backend | 124 passed, 223 warnings; 535.85 seconds. |
| Subway backend | 123 passed, 223 warnings; 405.96 seconds. |
| Disposable PostgreSQL | 6 passed, 2 warnings for each candidate. |
| Frontend | 36 tests passed; type checking, focused lint and production build passed. |
| Architecture, contracts, dependency consistency and all four source reproductions | Passed. |

Selections overlap and are not a unique-test total or a full-suite claim. [Hosted CI for the deployed source commit](https://github.com/Aravindbellcorp/Praxi-Agentic-AI-Builder/actions/runs/46061711153) completed successfully. Initial failing and superseded checks were retained, corrected and rerun; they were not used as activation receipts. The disposable PostgreSQL cluster was stopped after verification; production remains SQLite.

The recorded live backend probe returned two genuine RSS results. Yahoo and Brave returned no results for that probe rather than failing to import the SDK. Public provider failures and empty results remain possible; this repair does not promise uninterrupted search availability or fabricate fallback evidence.

The first post-dependency-fix normal Run was `run_715381259b5c49f691786073515fa3a9`. Its purchasing assessment and two public research tasks completed, with five results each. The final research task still exhausted its approved retries with `SEARCH_UNAVAILABLE`; the run remains failed and had zero external effect records. This was not presented as a successful full-workflow acceptance. Investigation then measured repeated full revision validation at approximately 1.18–1.37 seconds per call under profiling, and identified the additional timing defect corrected in section 24.

A separate public-only Overview prompt requested a supported dataset before preparing an executable plan. No workflow/run was created for that prompt. That planning clarification was retained in `subway-public-search-live.json`; the provider probe is a separate result and does not establish success for that prompt.

Refresh the browser fully and reopen the workflow. Inspect existing active or pending runs first. A historical failed run remains failed; inspect the newly verified run or use the normal Run path for an intentional new run. Review the exact recipient, destination and payload before approving any external action. Authenticated browser acceptance and actual external delivery remain separate outstanding checks.

Evidence for this initial fix is under `.local/public-search-fix-20261127T194624Z/`: `manifest.json`, backend and frontend gate directories, `deployment-result.json`, `database-backups.json`, `state-preservation.json`, `read-only-smoke.json`, `public-build-verification.json`, live verification JSON, correlated log examples and `final-verification.json`. Earlier failed or superseded test artifacts remain historical evidence and were not used for activation. Backups and private service configuration must not be published.

This initial fix installed `~~~~~~~~public-search-fix.conf`; the later timing fix and latest rollback reference are recorded in section 24. At that deployment, removing this override selected Phase 4 code. The newer timing-fix override now takes precedence; use the latest rollback reference in section 24. No database schema or production persistence-engine migration was performed.


## 24. Follow-up fix: search response timing under runtime supervision

Live acceptance of the dependency fix exposed a second defect. Full workflow revision validation was being performed concurrently by the owning runtime and the search wait loop. More importantly, the connector checked a backend's attempt deadline after expensive authority validation, so it could discard a response that had actually arrived before that backend deadline. The initial post-fix failed run in section 23 is retained as evidence of this remaining problem.

The search subprocess parent now records the actual response-arrival time before result validation and rejects responses arriving after the backend deadline. A worker/provider cannot choose that timestamp: the parent overwrites it. Fresh authority checks still run immediately before subprocess dispatch and before accepting results. Under the owning runtime's supervision, the inner wait loop uses the runtime's existing continuous checks and cancellation hook instead of compiling/revalidating the same workflow concurrently on every poll. Standalone calls retain their own wait checks. The enclosing invocation/run deadline still includes validation time; approved budgets and Registry timeout caps were not increased.

Five additional regression cases cover supervised versus standalone polling, timely versus late arrival despite expensive validation, rejection of a provider-supplied arrival timestamp, and killing/reaping a subprocess when the supervising authority check rejects execution. Existing cancellation, revocation, stale ownership, approval, retry, receipt and persistence checks remain required.

A controlled public-term probe with real full workflow validation returned three genuine search results in 6.199 seconds; the provider portion took 0.358 seconds. It sent explicitly public test terms, not the saved tenant query. This is a diagnostic observation, not a production load or provider-availability guarantee. Automatic approval review rejected an additional frozen-query probe because its external disclosure was not established; that rejected probe was not executed.

Activated **2026-11-27T20:42:29.452039+00:00**, UTC: release `public-search-timing-fix-20261127T202910Z-a20379779e11`, source commit `a20379779e116587f2d028ea6e3edf92be8f141c`, published on `stabilization/public-search-fix-20261127`. All five services passed authenticated readiness. This release reuses the initial hotfix's unchanged locked Python environment and byte-identical frontend build `1xsPeHsgtjW_U0skrdnwI`; the frontend source and all 320 runtime build files were compared. Frontend tests/type checking/lint/build were not rerun for unchanged frontend source. No dependency installation modified the live predecessor.

| Final timing-fix selection | Actual result |
| --- | --- |
| Shared backend | 126 passed, 2 skipped, 223 warnings; 552.65 seconds. |
| Simpsons backend | 129 passed, 223 warnings; 574.18 seconds. |
| Subway backend | 128 passed, 223 warnings; 405.06 seconds. |
| Disposable PostgreSQL | 6 passed, 2 warnings for each candidate. |
| Architecture, contracts, dependency consistency, source reproduction | Passed for all candidates. |

The two shared fixture skips have the same explicit reason described in section 23. Selections overlap and are not a full-repository test claim. [Hosted CI for this deployed source](https://github.com/Aravindbellcorp/Praxi-Agentic-AI-Builder/actions/runs/46064138569) completed successfully. The disposable cluster was stopped afterward. Ten consistent SQLite backups passed integrity checks; postactivation preservation and health checks are recorded with the live acceptance below.

Latest evidence directory: `.local/public-search-timing-fix-20261127T202910Z/`. Its manifest, source reproductions, backend gate receipts, `frontend-artifact-reuse.json`, backup/preservation records, authenticated smoke checks, served-build verification, `reported-workflow-verification.json`, `reported-workflow-search-evidence.json`, correlated log examples and `final-verification.json` distinguish the actual checks. Earlier failed attempts remain in the preceding release evidence. Selected superseded shared-database backup files were retained with lossless gzip compression to recover deployment storage; decompressed SHA-256 values were verified before removing the uncompressed duplicates. Each has a `compressed-backup-manifest.json` beside it. Decompress the indexed file before using a historical backup path; current databases and the latest backup set were retained.

The exact reported workflow `cw_ddb48a1007e0bbcd7bc9281b`, revision 1, was compiled and started through the normal authenticated API. Before execution, verification checked that all three external-write actions had immediate approval gates. The fresh run is `run_97eea2506ab3402aacff106a60a5dc65`, correlation `search_fix_existing_5cd376617a53faf0df0456ee`. It completed the assessment, all three public research tasks and `prepare_briefing_artifacts`, then reached **`paused_for_approval`** at `approve_publish_briefing_spreadsheet`.

Each public research task returned **five real results**. All six recorded agent/tool invocation contracts completed on their first attempt and retained measured timing. The run had no error code and **zero external action-effect records**. No spreadsheet, email or Calendar approval was submitted. Approval-gated publishing/delivery was not executed or qualified. The original reported run and the intermediate dependency-fix run remain failed in durable history; neither was rewritten or had its retry counter reset.

Before this new acceptance Run, all original revision, tenant/source-binding and action-effect rows matched the ten preactivation backups, and schedule configurations remained equal. Authenticated APIs, active worker heartbeats, tenant rejection checks, private operational logs, served frontend assets and final source/build/service metadata checks passed. The preceding public-only prompt's dataset clarification remains a separate planning limitation; this acceptance used the existing authorized business workflow.

The latest override is `~~~~~~~~~public-search-timing-fix.conf`. Inspect current service drop-ins before rollback. Removing only this override from the five services, reloading systemd and restarting those services selects the initial dependency/UI fix in section 23, with current databases retained. The older Phase 4 rollback commands are historical and do not remove these newer overrides. No schema or production persistence migration was performed.

Operational logs can be discovered through the active service WorkingDirectory/PID as in section 22. Fully reload the browser, reopen Purchasing Exceptions Briefing and inspect the latest run before intentionally starting another. Historical failed runs remain failed. Completion of research/report preparation or a pending action approval is not proof of email, Calendar or spreadsheet delivery. Authenticated browser acceptance, provider-specific external-write qualification and the previously recorded roadmap/dependency limitations remain outstanding.
