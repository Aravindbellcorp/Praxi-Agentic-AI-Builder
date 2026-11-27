# P1-A tasks and validation receipt

- [x] Read approved scope, repository instructions and existing helper boundaries.
- [x] Record pre-change preservation hashes in /tmp/subway-p1a-preservation.json.
- [x] Create OpenSpec planning before implementation.
- [x] Implement the unwired bounded helper and synthetic sidecar fixture.
- [x] Implement and pass all 12 focused acceptance cases with no network/database I/O.
- [x] Run relevant existing pure-code regressions and contract/spec validation; report the pre-existing failure below.
- [x] Verify exact six-file allowlist and protected source/configuration hashes; report live-database preservation limitation below.

## Implemented boundary

Only these six new files were added:

1. `workflow_api/procurement_reference_preview.py`
2. `tests/test_procurement_reference_preview.py`
3. `tests/fixtures/procurement-reference-preview-v1.json`
4. `openspec/changes/subway-offline-procurement-reference-preview/proposal.md`
5. `openspec/changes/subway-offline-procurement-reference-preview/tasks.md`
6. `openspec/changes/subway-offline-procurement-reference-preview/specs/subway-offline-reference-preview/spec.md`

No existing file was edited. The helper is not imported/registered by application
entry points. It reuses GoogleConnections.identity, fingerprint and ApiFailure;
it does not instantiate their owning services. Current authority and owned snapshot
manifest callbacks are mandatory at entry and return. Optional adjacency traversal
retains original directed predicates and stays separate from strict join_rows.

Synthetic fixture: 9 records, 10 descriptors, 23,538 bytes. The seven definition
metadata objects match the original consolidated mapping exactly, including method,
validation extent/statistics, cardinality, limitations, provenance and no-join-authority
qualification. Their hashes are pinned separately from synthetic instance provenance.
No original customer instance rows are in the fixture. All instance assertions are
`synthetic_fixture` / `test_only`; no canonical metric or business policy is accepted.

Source mapping SHA256: `df730690d46a86f63e7a121d42506791d835b710b458bec4956aa5f7ae131a2f`.
Architecture SHA256: `e99551bbf593ab2a75259f6a595ae346a74c8b01e3bd63b21e7d8479bb8ce128`.
Fixture SHA256: `b19dfb5d413c92c74afb3e8c5c51057a227b981b90b77de1f96eb954043fd223`.

## Actual test commands and results

Focused command (2026-11-23):

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q -p no:cacheprovider tests/test_procurement_reference_preview.py
```

Final: **12 passed, 2 existing jsonschema RefResolver deprecation warnings, 0.75 s**.
Twelve functions correspond to P1A-01 through P1A-12, with multiple negative variants
inside each. They cover both synthetic tenant directions, source/root spoofing, typed
identity, all seven relationships, parent scoping, absence/dangling/ambiguity, separate
stage directions, evidence restrictions, reference-only privacy, revocation/pinning,
cycle/determinism/limits/duplicates/conflicts, unchanged strict joins and cold-import
I/O guards. The first run had a stale-hash test setup error (11 passed/1 failed);
resealing had undone the deliberate stale hash. A later added unsupported-entity
negative also initially failed in its fixture setup, before reaching the helper.
Both test setup errors were corrected; final passing output is the acceptance result.
Scalar-descriptor conflicts and duplicate physical array positions were tightened
within the original identity-validation scope, not by expanding supported relationships.

Existing regression command, invoked via `pytest.main` under a process-wide audit
hook that rejects `sqlite3.connect` and `socket.connect`:

```text
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B
pytest.main(['-q','-p','no:cacheprovider',
 'tests/test_registry.py', 'tests/test_planner.py',
 'tests/test_query_envelope_bindings.py',
 'tests/test_data_queries.py::test_grouping_nulls_and_empty_count',
 'tests/test_data_queries.py::test_model_contract_and_failure_sanitization',
 'tests/test_data_queries.py::test_timestamp_filters_normalize_and_reject_ambiguous_values',
 'tests/test_data_queries.py::test_large_integer_result_is_preserved_and_huge_constants_fail'])
```

Actual: **57 passed, 1 failed, 10 subtests passed, 2 warnings, 1.47 s**.
Failure: `test_other_bindings_are_never_reinterpreted[dependency]` in existing
`tests/test_query_envelope_bindings.py:38`. Existing goal_inputs normalizes the
binding path even when the dependency list is empty. A separate process reproduced
that exact failure without importing P1-A: **1 failed, 0.23 s**. Both the test file
and `workflow_api/goal_inputs.py` match pre-change baseline hashes. This is an
existing out-of-scope defect; it was not fixed or hidden. No all-regressions-pass
claim is made. Database-backed/HTTP/customer workflow tests were not run because
P1-A explicitly excludes database creation and application integration.

Contract validation:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv-integrations/bin/python -B scripts/validate_contracts.py
```

Result: **Shared contract schemas and fixtures are valid.** No shared contract changed.

OpenSpec validation, using the already installed local CLI (no package install):

```sh
OPENSPEC_TELEMETRY=0 DO_NOT_TRACK=1 node /home/raf/.npm/_npx/abab5bd700860149/node_modules/@fission-ai/openspec/bin/openspec.js validate subway-offline-procurement-reference-preview --strict
```

Result: **Change is valid.** `git diff --check`, new-file whitespace checks and AST
parsing passed. An independent metadata check confirmed each fixture's definition
extent exactly equals the original mapping record, rather than merely agreeing
with helper constants.

## Preservation evidence and limits

Pre-change receipt: `/tmp/subway-p1a-preservation.json`, SHA256
`3548df70f5dbb9e08548a96e761fdfc814f04b5ba560f60b4adfd7975ae152dd`.
Final comparison receipt: `/tmp/subway-p1a-final-preservation.json`. These are
temporary operational receipts, not extra repository/application files.

Baseline: 7,576 existing files, including previous mapping/architecture/P0/proposal
deliverables, existing application/tests/shared contracts, deployed backend copies,
tenant configuration/credentials and systemd configuration. **7,574 hashes unchanged**;
all protected code, configuration, credentials, source-binding manifest files and
previous deliverables unchanged. Git status delta contains exactly the six additions
above and preserves unrelated existing work.

**Two active files changed byte hashes during the review:**
`.local/tenants/subway/workflows.sqlite3` and
`.local/tenants/simpsons/workflows.sqlite3`. Both customer services were running.
Neither P1-A nor its tests opened a database connection, and no SQL, migration,
source registration, workflow execution, configuration mutation, service restart or
customer operation was performed. File hashing reads bytes only. No causal claim
about the services' writes is made. Because no logical production-row baseline was
read (to preserve the approved offline/no-extraction scope), byte hashes do **not**
independently certify that all workflow/source-connection rows stayed identical.
No restoration or production inspection was attempted to turn this limitation into
a passing claim. Existing customer behavior is supported here by unchanged code/
configuration and pure-code regressions, not a live workflow acceptance test.

## Deviations, limitations and next separate approval

No implementation-scope/file-list deviation. Full production preservation certification
is limited as described above, and the broader regression run is not fully green.
The callback manifest comparison is deliberately fail-closed: boolean permission
alone cannot authorize a caller-supplied snapshot. No per-person IAM, raw payload
reader, persistent sidecar, query cache, database, worker or API is implemented.
Depth/record/edge limits and immutable definition pins intentionally reject broader
queries. The original 42 T cases are not all covered by these 12 helper tests.

P1-A is implemented and its focused synthetic acceptance passes. This is **not**
production readiness, complete ontology integration or P1-B authorization.

Recommended separately proposed P1-B: read-only validation of an explicitly approved,
bounded/redacted slice of the already supplied offline Finance V2 archive, without
live source connections, imports or databases. First obtain approval for exact archive
hash, collection/field allowlist, record count, extraction/redaction procedure, new
files and acceptance tests; keep all 22 business decisions unresolved. Verify actual
PO/receipt/approval reference and parent identity compatibility against P1-A while
retaining source evidence, no-payload output and strict distinction between real
snapshot validation and synthetic tests. Do not begin it automatically.
