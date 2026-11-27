# Isolated domain tasks and validation receipt — actual acceptance blocked

- [x] Read existing mapping, contributor instructions and P1-A/P1-B mechanisms.
- [x] Record scope, nine repository files and boundaries in OpenSpec before code.
- [x] Implement private v3 catalog, metadata projector and same reference resolver.
- [x] Preserve one-to-many PR/PO, parent/index identity, source generation, tiers and safe issues.
- [x] Implement bounded offline scanner and test-local independent source oracle.
- [x] Pass synthetic gate before real execution (68 passing at that gate).
- [ ] Pass actual-source comparison: one attempt stopped DOMAIN_SCHEMA_INCOMPATIBLE.
- [x] Correct documented allocationId schema assumption using existing metadata only.
- [x] Complete reusable seven-member technical projection, without additional source access.
- [x] Final synthetic/legacy verification: 75 passed, 2 actual tests deselected, 2 existing warnings, 10.50 s.
- [x] Guarded existing regressions: 57 passed, 1 known baseline failure, 10 subtests passed, 2 warnings, 1.48 s.
- [x] Shared-contract validation and strict scoped OpenSpec passed.
- [x] Non-database preservation: 67,182 compared, 21,357 Simpsons-named, no unexpected changes or missing files.
- [x] Record blocked attempt, test commands, exact files, coverage and limitations; stop before live integration.

## Actual source stop

Command (one execution, before the allocation schema correction):
```sh
SUBWAY_DOMAIN_REAL=1 PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q --tb=no -p no:cacheprovider tests/test_procurement_domain_projection.py::test_actual_finance_v2_domain
```
Result: **1 failed**, 2 existing warnings, 2.96 s. Sanitized receipt:
DOMAIN_SCHEMA_INCOMPATIBLE. No independent comparison completed, no new actual matches
are verified, and actual unresolved counts are unknown. This failed receipt did not
capture field/ordinal, pass progress or phase peaks; no numbers are reconstructed.
The archive was not opened again after the stop. The corrected allocation field and
final projector are synthetic-tested only. No automatic retry is allowed.

## Final synthetic and legacy command

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q --tb=short -p no:cacheprovider tests/test_procurement_domain_projection.py tests/test_procurement_reference_preview.py tests/test_procurement_reference_snapshot.py -k 'not actual_finance and not real_snapshot'
```
**75 passed**, 2 deselected, 2 warnings, 10.50 s: 29 new synthetic cases, 12 P1-A
cases, 34 P1-B synthetic/memory/oracle cases. Includes source-scale invented-record
memory admission, deny-by-default payloads, repeated arrays/child keys, one-to-many,
missing/null/dangling/ambiguous/unsupported/candidate/withheld/misparented cases,
foreign tenant/owner/source/generation, revocation, evidence/provenance tampering,
unchanged strict joins, deterministic traversal and independent fault injection.

## Guarded existing regressions

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B - <<'PY'
import sys
def deny(event,args):
 if event in {'sqlite3.connect','socket.connect','subprocess.Popen','os.system'}:raise AssertionError('forbidden regression I/O')
sys.addaudithook(deny)
import pytest
raise SystemExit(pytest.main(['-q','--tb=short','-p','no:cacheprovider',
 'tests/test_registry.py','tests/test_planner.py','tests/test_query_envelope_bindings.py',
 'tests/test_data_queries.py::test_grouping_nulls_and_empty_count',
 'tests/test_data_queries.py::test_model_contract_and_failure_sanitization',
 'tests/test_data_queries.py::test_timestamp_filters_normalize_and_reject_ambiguous_values',
 'tests/test_data_queries.py::test_large_integer_result_is_preserved_and_huge_constants_fail']))
PY
```
**57 passed, 1 failed, 10 subtests passed**, 2 warnings, 1.48 s. The failure remains
`test_other_bindings_are_never_reinterpreted[dependency]`: the existing goal_inputs
final normalization loop rewrites the path despite no dependency. This baseline
issue predates P1-A. Neither its code nor its test was changed.

```sh
PYTHONDONTWRITEBYTECODE=1 .venv-integrations/bin/python -B scripts/validate_contracts.py
OPENSPEC_TELEMETRY=0 DO_NOT_TRACK=1 node /home/raf/.npm/_npx/abab5bd700860149/node_modules/@fission-ai/openspec/bin/openspec.js validate subway-offline-procurement-domain --strict
```
Both passed. Changed Python AST/whitespace checks passed.

## Exact repository changes

Modified:
- workflow_api/procurement_reference_preview.py
- tests/test_procurement_reference_snapshot.py (historical B16 byte pin becomes compatibility check)

Created:
- workflow_api/procurement_domain_projection.py
- scripts/validate_subway_procurement_domain.py
- tests/test_procurement_domain_projection.py
- openspec/changes/subway-offline-procurement-domain/proposal.md
- openspec/changes/subway-offline-procurement-domain/tasks.md
- openspec/changes/subway-offline-procurement-domain/specs/subway-offline-procurement-domain/spec.md
- .local/gap-evidence-20261123/subway-procurement-domain-v1/VALIDATION-REPORT.json

The fresh hash baseline is /tmp/subway-domain-before.json; only the two approved
existing files changed. No database/WAL was read for preservation; live workflow or
source rows are unobserved and not certified. The fresh baseline omitted the old
P1-B JSON receipt: its current status/nested historical receipt hashes were checked,
and no operation wrote it, but a fresh before/after byte comparison is unavailable.
No real rows/keys/business payloads were persisted; only sanitized receipts.

## Capabilities and gaps

Working internal components can project PR/line/allocation, reservation/movement,
PO/line/charge, GRN/line/received-charge and cycle/stage identities, then answer bounded
reference questions through the same trusted-source preview. PR->PO arrays and the
reverse source references stay separate and one-to-many. Supported questions concern
which qualified records reference each other, containment, source provenance and safe
unresolved states. They do not answer monetary, posting, store-master, policy or IAM
questions. Existing P1-B real evidence remains limited to its original selected slice.

New actual-source coverage is unaccepted. No functional UI/API, deployment, live
source registration, database, ingestion, budget master, ledger bridge, currency
rules, retention policy or shared-contract change exists. Stop here; a separately
reviewed corrected source-validation attempt is the next prerequisite to actual-source
acceptance, followed by an independently approved integration proposal if desired.

## Authorized schema blocker resolution — work in progress

- [x] Read current projector, validator, pinned mapping, original receipt and contributor requirements.
- [x] Record exact seven-file correction boundary before code; capture fresh preservation hashes.
- [ ] Implement schema preflight and synthetic diagnostic/privacy regressions.
- [ ] Execute one four-collection preflight; identify every consumed schema assumption.
- [ ] Correct only confirmed schema variants and pass synthetic compatibility gates.
- [ ] If compatible, run one guarded actual validation plus independent reread.
- [ ] Record actual comparisons, phase peaks, coverage, preservation and stop.

## Schema blocker resolution — bounded actual validation passed

- [x] Exhaustive preflight on exactly the four approved collections.
- [x] Source-confirmed allocationId string identity and full parent/index rule.
- [x] No further projector edits required; all consumed schema assumptions compatible.
- [x] Synthetic schema variants/privacy/multiplicity, source-scale oracle memory and metadata admission passed before real validation.
- [x] One production pass + independent oracle reread passed; no retries or extra collections.
- [x] Nine full-population reference digests/counts agreed; 168 selected-component comparisons passed.
- [x] Final synthetic/compatibility, guarded regressions, contracts and OpenSpec complete.
- [x] Protected-file hashes and nested historical receipt hashes checked; stop without integration.

### Observed schema findings

The initial mistaken field was `purchaserequests.items[].allocations[]._id`:
projector-required string, actually absent in all 994 objects. The correct native
field `allocationId` is a string in all 994, never null/absent, with zero repetitions
within a physical line and zero global repeats in this snapshot. No new uniqueness
policy or fallback ID was introduced. The prior generic failure lacked a document
locator; it remains preserved, rather than retrospectively altered.

All consumed schema fields passed. PO/PR line IDs and PO charge IDs are strings;
all four top-level IDs, prId and observed purchaseRequestId selectors are integers.
All expected nested containers are lists of objects. PO lines: 23,336; PR lines:
994; allocations: 994; PO charges: 159. Original PO item arrays can reach 95 and PR
item arrays 61; helper limits were not raised and oversized components were excluded
as complete components, never cut down. Actual PO approvalId includes 8 absent and
2 null values; PR approvalId includes 19 null. These fields were schema-checked but
not newly relationship-validated against excluded approval collections.

### Real-source evidence

| Relationship | Scope | Matched observations | Null selectors |
| --- | --- | ---: | ---: |
| REL0060 | PO -> PR | 229 | 5,663 |
| REL0061 | PR -> PO array | 229 | 0 |
| REL0070 | reservation -> PR | 245 | 0 |
| REL0078 | movement -> PR | 800 | 0 |
| REL0166 | PO line -> own PR line | 293 | 23,043 |
| REL0157 | PO contains line (supported derivation) | 23,336 | 0 |
| REL0158 | PR contains line (supported derivation) | 994 | 0 |
| REL0159 | PR line contains allocation (supported derivation) | 994 | 0 |
| REL0161 | PO contains charge (supported derivation) | 159 | 0 |

Verified-reference observations total 1,796, supported containment observations
25,483. No promotion of structural evidence. Other unresolved states were absent in
these nine populations; synthetic negatives remain test_only. PR arrays have an
observed maximum of eight POs, not a policy bound. Selected complete component:
14 records, 17 descriptors, 2 POs, 2 PO lines, 1 PR/line/allocation/reservation/charge
and 5 movements. It had no unresolved selectors. All 168 traversal comparisons passed.
291 components exceeded bounds and 5,573 lacked shape; neither was truncated.

### Actual commands/results

Schema-only preflight (one execution):
```sh
SUBWAY_SCHEMA_PREFLIGHT=1 PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q --tb=no -p no:cacheprovider tests/test_procurement_domain_projection.py::test_actual_schema_preflight
```
**1 passed**, 2 existing warnings, 4.86 s (Budget 4.456 s).

Real production + independent reread (one execution):
```sh
SUBWAY_DOMAIN_REAL=1 PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q --tb=no -p no:cacheprovider tests/test_procurement_domain_projection.py::test_actual_finance_v2_domain
```
**1 passed**, 2 existing warnings, 23.26 s (Budget 22.840 s).

Final synthetic/compatibility:
```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q --tb=short -p no:cacheprovider tests/test_procurement_domain_projection.py tests/test_procurement_reference_preview.py tests/test_procurement_reference_snapshot.py -k 'not actual_ and not real_snapshot'
```
**82 passed**, 3 actual tests deselected, 2 existing warnings, 16.57 s. This includes
36 domain/schema cases, 12 unchanged P1-A cases and 34 unchanged P1-B synthetic cases.
The source-scale independent oracle and metadata admission checks passed before actual
validation. All source opt-in tests have receipt gates preventing automatic reruns.

The guarded existing regression command above was rerun unchanged: **57 passed,
1 known baseline failure, 10 subtests passed**, 2 warnings, 1.53 s. Normalization
failure `test_other_bindings_are_never_reinterpreted[dependency]` remains unfixed.
Shared-contract validation and strict OpenSpec commands above both passed again.
Changed Python AST and whitespace checks passed.

### Accounting

Unchanged 64,000,000-byte cap, 45-second validation deadline, 50,000 documents/pass,
25 helper records, 50 descriptors, 256 KiB input and depth 2. Preflight used its
explicitly planned separate Budget. No reset occurred between production and oracle.
Accounted footprints include traced allocations, instrumentation, native/decode/growth
reservations and scratch; they are not total process RSS limits.

| Phase | Peak accounted bytes |
| --- | ---: |
| Schema preflight (whole pass) | 6,925,379 |
| Definition metadata | 49,052,536 |
| Archive pin | 4,361,563 |
| Domain projection | 22,860,140 |
| Population reference checks | 36,732,022 |
| Independent reread | 27,044,744 |
| Independent reference/component checks | 49,657,397 |
| Selected helper traversal | 9,852,145 |

Each of the three authorized passes read 7,156 documents / 16,282,427 expanded bytes.
Validation two-pass total: 32,564,854 bytes; including preflight: 48,847,281 bytes.
Detailed hash pins, trace peaks, reservations, counters and complete field-state/type
findings are in the sanitized JSON receipt. No raw keys or source payload persisted.

### Exact changes and preservation for this correction

Only six existing files changed:
- scripts/validate_subway_procurement_domain.py
- tests/test_procurement_domain_projection.py
- openspec/changes/subway-offline-procurement-domain/proposal.md
- openspec/changes/subway-offline-procurement-domain/tasks.md
- openspec/changes/subway-offline-procurement-domain/specs/subway-offline-procurement-domain/spec.md
- .local/gap-evidence-20261123/subway-procurement-domain-v1/VALIDATION-REPORT.json

The projector, preview helper, P1-A/P1-B tests/fixture, old P1-B driver and existing
application code stayed byte-identical to the fresh correction baseline. No additional
source assumptions needed correction. Metadata validation was moved before bulk source
ownership under the same Budget, not outside accounting. The independent source oracle
continues to make its own projection/matching/DFS/component decisions.

Fresh baseline /tmp/subway-schema-before.json: 67,189 non-database files, including
21,357 Simpsons-named paths. No unexpected changes or missing files. Previous domain
failure, schema-preflight receipt and original generic failure remain nested as exact
UTF-8 with verified hashes. Historical P1-B receipt hash remains unchanged. No DB/WAL
contents or private deployed workflow/source rows were inspected; their row state is
not certified by file hashes. No services, configuration, live connections, Registry,
runtime, compiler, shared contracts or deployed workflows were changed.

### Remaining scope limits

Acceptance is for these nine reference populations and one complete bounded component
in four offline collections. New PR approval/history and received-charge references
remain synthetic-only; old P1-B GRN/cycle/stage evidence is historical and unchanged.
No amounts, accounting, store-master resolution, policy enforcement, full-snapshot
helper traversal or production readiness is inferred. No schema assumption remains
unresolved in this scoped preflight. Stop here; no builder integration is authorized.
