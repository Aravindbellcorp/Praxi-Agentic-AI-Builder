# Sales coverage tasks

- [x] Inspect mapping, accepted evidence, reporting formula bindings and UEM blocks.
- [x] Define deterministic selection, exact seven-file scope, resource and stop gates.
- [x] Extend existing adapter/reader/oracle with bounded partition mode and raw UEM.
- [x] Pass synthetic selection, quality, lineage, authority, privacy and fault gates.
- [x] Execute one two-pass, single-deadline real coverage acceptance.
- [x] Validate compatibility, guarded regressions, contracts/OpenSpec and preservation.
- [x] Record independent real coverage separately from schema/synthetic evidence; stop.


23 November 2026 UTC — actual results:

- Final pre-source synthetic gate: **105 passed**, four source cases deselected,
  two existing jsonschema warnings, 52.25 s. Includes all 76 prior Sales cases,
  Actual golden equivalence and new independent three-member replay/quality/source-
  selection/identity/block/lineage/population/fault/privacy/bound checks. Synthetic
  missing/null/invalid/NaN inputs are derivatives, never actual-source evidence.
- Exactly one actual acceptance: **1 passed**, pytest 7.37 s; one measured gate
  **6.939 s**, accounted peak **19,129,329 / 64,000,000 bytes**, deadline45 unchanged.
  Two projection passes, each Actual/AOP/UEM once; 1,518 candidate rows per pass.
  Production expanded bytes 2,883,584; independent bytes 2,867,200; cumulative
  5,750,784. Read-ahead differs by parser, same exact decoded candidate rows.
- Independently matched: **46 partitions, 347 physical identities/period states,
  2,082 exact numeric observations, 126 ratio results and 126 sum results**.
  Raw values and native-lexeme hashes checked exactly; sums exact Fraction; ratios
  relative/absolute tolerance1e-36 for existing Decimal38. Source selection, metadata,
  provenance, definition/instance scope and exact populations independently reproduced.
- Combined Sales + P1-A/P1-B/Procurement compatibility: **219 passed, 12 deselected**,
  two existing warnings, 85.29 s. Deselections: real-source cases, two unchanged slow
  Procurement resource cases, and Actual-golden case by broad name pattern; golden
  passed in the explicit 105-case gate. Test-suite elapsed is not a split acceptance.
- Guarded Registry/planner/query regressions: **57 passed, 1 known baseline failed,
  10 subtests passed**, two existing warnings, 1.48 s. Unchanged defect:
  test_other_bindings_are_never_reinterpreted[dependency]. No unrelated fix.
- Contracts and strict OpenSpec validation pass. All **67,201** pre-existing non-DB
  files compared: only three allowlisted Sales source/test edits, no unexpected or
  missing files; **20,788** Simpsons-related files unchanged. Previous Actual,
  AOP and Procurement receipts remain byte-exact, including all archived failures.

Real selected source coverage (not complete monthly or source populations):

| Source scenario | Partitions | Rows | Raw observations | Ratio checks | Sum checks | Period extent |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Sales Actual | 30 | 179 | 1,074 | 90 | 90 | Apr2023–Sep2025, 30 months |
| Sales AOP plan | 12 | 120 | 720 | 36 | 36 | Apr2025–Mar2026, 12 months |
| UEM before_subtotal | 2 | 24 | 144 | 0 | 0 | undated; rows2–25 |
| UEM after_subtotal | 2 | 24 | 144 | 0 | 0 | undated; rows464–487 |

All 2,082 selected numeric observations are observed; no selected measure is missing,
null or invalid. All 48 selected UEM periods are null and remain explicitly undated.
Actual and AOP are never combined; before/after UEM are never summed or deduplicated.
The 347 period checks include those 48 undated states, not 347 distinct dates.

Candidate schema coverage:
- Actual rows2–513:512 rows, first179 chosen by deterministic month/physical-position
  rule; remaining333 schema-only. Oct2025–Jan2026 not reached. 30,063 rows outside
  this window are not checked by this increment.
- AOP rows2–513:512 rows,120 chosen; remaining392 schema-only. All twelve months
  reached, no complete-month/store claim. Other16,570 rows not reread here; prior
  accepted AOP full17,082-row schema evidence remains separately pinned historical
  coverage, not newly independent full-source metric validation.
- UEM rows2–495:494 rows,48 chosen; remaining446 schema-only (includes rows461–463).
  All494 Month cells null. Placeholders461/462 each have six null measures; subtotal
  row463 has six observed numeric cells but is never a business observation.
  Remaining609 UEM rows not checked; applicability/version/store overlap unresolved.

Only Month/Revenue/Traffic/Store Days/stored ADS/ADT/APC interpreted. Other columns
and business identities not resolved. Exact selected and schema-only row lists are
in the sanitized receipt; candidate source facts outside selected pages receive no
actual metric claim. Historic duplicate-key counts remain mapping evidence only.

Calculated definitions: ADS pl:F1475, ADT pl:F1493, APC pl:F1511; new reporting sums
Store Days pl:F1547, Revenue pl:F1549, Sales Traffic pl:F1555. Frozen mapping versions,
evidence refs, source bindings and identical numerator/denominator row manifests.
No UEM formula binding is invented. Missing/null/invalid inputs withhold affected
results; zero denominators remain explicit. Original source guard-to-zero lineage is
retained. No cohort/filter/percentage/Traffic defect is silently corrected; versioned
ledger references Q_AMEX, Q_TRAFFIC, SALES_SHARE_UNITS and original ratio guards.
All are observed source behavior, not canonical business policy. All22 decisions open.

| Phase | Accounted peak bytes | Seconds |
| --- | ---: | ---: |
| Pin verification | 2,180,418 | 0.027903 |
| Production candidates | 10,443,661 | 3.772869 |
| Private partitions | 18,442,870 | 0.780102 |
| Independent candidates | 19,129,329 | 1.892178 |
| Independent comparisons / report assembly | 15,121,609 | 0.464903 |

Whole-run traced peak8,513,305 bytes. Existing process RSS high-water623,321,088
reported separately; gate is incremental ownership/tracing/reservations, not RSS.
No tracing restart within execution. Existing scratch/instrumentation included;
4MiB streaming and8MiB helper admission unchanged. Every private page <=12 rows and
<=256KiB; no financial values, labels or fixtures persisted in the receipt.

Reproduction (source command records the single historical attempt; do not auto-rerun):

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q --tb=short -p no:cacheprovider tests/test_sales_observation_projection.py -k 'not actual_sales and not actual_aop and not aop_schema_preflight and not real_sales_coverage'
SUBWAY_SALES_COVERAGE_REAL=1 PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q --tb=no -p no:cacheprovider tests/test_sales_observation_projection.py::test_real_sales_coverage
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv-integrations/bin/python -B -m pytest -q --tb=short -p no:cacheprovider tests/test_sales_observation_projection.py tests/test_procurement_domain_projection.py tests/test_procurement_reference_preview.py tests/test_procurement_reference_snapshot.py -k 'not actual_ and not real_snapshot and not source_scale_two_phase and not aop_schema_preflight and not real_sales_coverage'
PYTHONDONTWRITEBYTECODE=1 .venv-integrations/bin/python -B scripts/validate_contracts.py
```

Procurement retains RECEIPT-BOUND COMPOSED ACCEPTANCE — NOT MONOLITHIC ACCEPTANCE,
73,728 matches and27 reverse-only disagreements. No Finance/P&L/Operations, crosswalk,
source registration, shared contract/runtime/planner changes, production, UI/API or
builder integration. Local auth callbacks remain test doubles, not deployed IAM.
Supported answers: approved page source observations, dates/undated states, six mapped
Sales reductions over exact page populations, explicit quality and coverage. No
canonical KPI, full-month/global/store answer or Actual/AOP reconciliation.
Stop after this increment; no next domain or deployment started.
