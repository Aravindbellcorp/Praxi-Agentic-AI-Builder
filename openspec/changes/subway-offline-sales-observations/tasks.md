# Offline Sales Actual increment

- [x] Read consolidated source/formula evidence, P0 and existing ontology/query/auth primitives.
- [x] Define seven-file scope and twelve-row/three-formula acceptance boundary before implementation.
- [x] Implement pure scoped observation adapter and bounded offline validator.
- [x] Pass synthetic quality, identity, authority, lineage, precision and independence gates.
- [x] Run one guarded actual prefix validation with independent raw-source calculations.
- [x] Validate compatibility/contracts/OpenSpec, preservation, and record results/limitations.


Actual results, 23 November 2026 UTC:

- Synthetic admission/oracle gates: **35 passed**, 1 real test deselected, 2 existing
  jsonschema deprecation warnings, 0.75 s. Mapping lineage independently pinned.
- One actual source attempt: **1 passed**, 2 existing warnings, pytest 0.47 s;
  guarded validation 0.093 s. Exactly two 32,768-byte prefix reads, 12 rows each.
  All 72 observations, 12 identities, 12 dates and three exact-rational metric
  comparisons passed. Selected dates: 2023-04-01 and 2023-05-01. All 72 numeric
  observations present/valid; no selected missing/invalid measures. ADS/ADT/APC
  calculated over the identical twelve-row manifest; tolerance 1e-36 for Decimal38.
- Final Sales + existing P1-A/P1-B/domain suite: **150 passed**, 8 deselected,
  2 existing warnings, 32.12 s. Deselections exclude source attempts and two slow
  synthetic resource gates, which were run separately: **2 passed**, 61.71 s.
  These are independent synthetic tests, not a split actual-source deadline.
- Guarded Registry/planner/query regressions: **57 passed, 1 known baseline failed,
  10 subtests passed**, 2 existing warnings, 1.49 s. The unchanged failure is
  test_other_bindings_are_never_reinterpreted[dependency]; do not fix in this scope.
- Shared contracts and strict OpenSpec validation pass.
- All **67,190** pre-existing non-database files remain byte-identical, including
  **20,788** Simpsons-related files. No missing baseline files. Procurement receipt
  SHA256 remains 95ba6640fe1ec8b607bbed2cab13ceb07580835f6a6578ef5f22f14acd4643cc.
  Its RECEIPT-BOUND COMPOSED ACCEPTANCE — NOT MONOLITHIC ACCEPTANCE, 73,728 matches,
  27 reverse-only disagreements, historical receipts and unresolved decisions remain.

Per-phase incremental accounted peaks (bytes), elapsed phase seconds:

| Phase | Accounted peak | Seconds |
| --- | ---: | ---: |
| Pin verification (initialization) | 2,176,805 | 0.026277 |
| Production prefix | 5,467,786 | 0.022658 |
| Private projection | 9,570,536 | 0.019979 |
| Independent prefix | 6,215,731 | 0.013484 |
| Independent comparisons/final pins | 2,067,288 | 0.009877 |

Whole-run accounted peak **9,570,536 / 64,000,000**; 45-second deadline unchanged.
Peak traced bytes 654,920. Existing-process RSS high water 623,321,088 is reported
separately; this gate measures incremental ownership/tracing/reservations, not RSS.
No tracing restart during the run. XML native/parser allowance 4 MiB, bounded prefix
input 2 MiB per reader, helper admission 8 MiB, original instrumentation/scratch floor.

Reproducible commands (never automatically rerun the actual-source test):

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q --tb=short -p no:cacheprovider tests/test_sales_observation_projection.py -k 'not actual_sales'
# Exactly one actual attempt was executed after synthetic gates:
SUBWAY_SALES_REAL=1 PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q --tb=no -p no:cacheprovider tests/test_sales_observation_projection.py::test_actual_sales_prefix
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q --tb=short -p no:cacheprovider tests/test_sales_observation_projection.py tests/test_procurement_domain_projection.py tests/test_procurement_reference_preview.py tests/test_procurement_reference_snapshot.py -k 'not actual_ and not real_snapshot and not source_scale_two_phase'
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q --tb=short -p no:cacheprovider tests/test_procurement_domain_projection.py::test_performance_source_scale_two_phase_reference_work tests/test_procurement_domain_projection.py::test_completion_source_scale_two_phase
PYTHONDONTWRITEBYTECODE=1 .venv-integrations/bin/python -B scripts/validate_contracts.py
```

All seven new files only; no shared/customer/runtime modification. Source numeric
values are not persisted. Full 30,575-row coverage, canonical store dimensions,
Finance/Operations execution and all 22 business decisions remain incomplete.
Stop after this increment; no deployment/integration or next source attempt.
