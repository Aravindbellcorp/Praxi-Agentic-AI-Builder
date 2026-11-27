# Sales AOP tasks

- [x] Inspect mapped source, scenario, grain, formulas and existing adapter/validation.
- [x] Define exact scope, file allowlist, preflight and acceptance boundaries.
- [x] Extend existing adapter/reader/oracle; preserve Actual behavior.
- [x] Pass synthetic equivalence, source/schema/state/privacy/authority/bounds gates.
- [x] Execute one bounded AOP schema preflight; stop if incompatible.
- [x] If compatible, execute one bounded two-reader real AOP acceptance.
- [x] Run compatibility, guarded regressions, contracts/OpenSpec and preservation.
- [x] Record exact evidence, coverage/limits, unresolved decisions and stop.


Actual results — 23 November 2026 UTC:

- Synthetic Sales gates: **76 passed**, three source tests deselected, two existing
  jsonschema deprecation warnings, 1.10 s. This includes all 35 legacy Sales cases,
  default Actual golden hash 245d6d7d1e1cd340842ec649786ab87aeee4872cf0501c6cfb563a5c48c2f273,
  AOP state/identity/scenario/type/privacy/source binding, signed/fractional planning,
  zero denominator, duplicate position/equal-valued rows, independent fault cases,
  and failed/stale preflight, code/source/version/count/period/bound rejection.
- One actual preflight: **1 passed**, pytest 40.16 s; measured gate **39.765 s**.
  One complete AOP XML stream: 30,408,633 expanded bytes, **17,082 physical rows**.
  Month and each six numeric fields observed 17,082 times (102,492 numeric schema
  checks; 119,574 total required cells). Missing/null/invalid counts all zero.
  Dates are monthly, 1900 date system, April 2025–March 2026. Scenario is worksheet-
  bound SALES_AOP / plan; physical worksheet row identity, no store crosswalk.
- One actual acceptance after preflight/source/code binding: **1 passed**, pytest
  0.52 s; ONE measured acceptance **0.111 s**. Two 32,768-byte prefix reads, 12 rows
  each. All **72 observations, 12 identities, 12 periods and three ratio results**
  independently matched. Selected source dates April–September 2025, twelve original
  rows 2–13. All selected numeric observations observed; missing/null/invalid zero.
  ADS/ADT/APC calculated with reviewed Sales definitions pl:F1475/F1493/F1511;
  exact Fraction oracle, relative/absolute tolerance 1e-36 for existing Decimal38.
- Combined Sales + P1-A/P1-B/domain compatibility: **190 passed, 11 deselected**,
  two existing warnings, 32.39 s. Deselections exclude source tests, unrelated slow
  Procurement resource cases and the AOP Actual-golden test by name pattern; the
  golden test passed in the explicit 76-case synthetic gate above. No Procurement
  source replay or extra Actual/AOP source retry occurred.
- Guarded existing Registry/planner/query regressions: **57 passed, 1 known baseline
  failure, 10 subtests passed**, two existing warnings, 1.57 s. Unchanged failure:
  test_other_bindings_are_never_reinterpreted[dependency]. No unrelated fix.
- Shared contract validation and strict OpenSpec validation pass.
- Preservation: **67,197** existing non-database files compared. Only the three
  allowlisted Sales code/test files differ; no unexpected or missing files. All
  **20,788** Simpsons-related files unchanged. Actual and Procurement receipt
  hashes remain the proposal's exact pins; all original receipts remain recoverable.
  Procurement's composed acceptance label, 73,728 matches and 27 reverse-only stage
  disagreements are unchanged. All 22 business decisions remain open.

Resource measurements:

| Gate/phase | Accounted peak bytes | Phase seconds |
| --- | ---: | ---: |
| Preflight initialization | 2,178,122 | included in gate 39.765 |
| Full AOP schema stream | 5,796,940 | included in gate 39.765 |
| Acceptance pins / preflight binding | 2,195,780 | 0.028806 |
| Production prefix | 5,505,084 | 0.035445 |
| Private projection | 9,604,365 | 0.021345 |
| Independent prefix | 6,264,693 | 0.014679 |
| Independent comparisons / preservation | 2,102,746 | 0.010287 |

Each gate keeps 64,000,000-byte/45-second limits. Acceptance is one deadline,
not a split of any prior acceptance. Preflight has 5.235 seconds measured deadline
headroom. Its full scan is schema evidence only; independent metrics cover the fixed
prefix. Whole-run traced peaks: preflight 478,923; acceptance 680,170 bytes. Existing
process RSS high-water 623,321,088 is reported separately, not relabelled accounted
memory. Existing tracing/instrumentation and scratch floor remain. No tracing restart
within either gate; 4 MiB XML reserve, 8 MiB helper admission and <=256 KiB private
output retained. No real financial values, store labels or source fixture persisted.

Reproduction (source commands are historical, never automatically rerun):

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q --tb=short -p no:cacheprovider tests/test_sales_observation_projection.py -k 'not actual_sales and not actual_aop and not aop_schema_preflight'
SUBWAY_AOP_PREFLIGHT=1 PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q --tb=no -p no:cacheprovider tests/test_sales_observation_projection.py::test_aop_schema_preflight
SUBWAY_AOP_REAL=1 PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q --tb=no -p no:cacheprovider tests/test_sales_observation_projection.py::test_actual_aop_prefix
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q --tb=short -p no:cacheprovider tests/test_sales_observation_projection.py tests/test_procurement_domain_projection.py tests/test_procurement_reference_preview.py tests/test_procurement_reference_snapshot.py -k 'not actual_ and not real_snapshot and not source_scale_two_phase and not aop_schema_preflight'
PYTHONDONTWRITEBYTECODE=1 .venv-integrations/bin/python -B scripts/validate_contracts.py
```

Supported questions: source-specific AOP row/month measures and source Sales ratios
over precisely these twelve rows, with explicit quality/denominator states. No full
month/source/store total or Actual comparison. Stored ratios stay distinct. INR is
report-assumed; currency unspecified; Traffic is source-specific projected traffic.
Source business duplicates are not deduplicated or independently re-counted by this
increment: 732 normalized/660 full-label extras remain pinned mapping evidence.
Local trusted callbacks are acceptance doubles, not deployed per-person IAM.
No Finance/Operations/UEM, customer/shared contracts/runtime, UI/API or integration
change. No next increment begun; stop after this bounded offline implementation.
